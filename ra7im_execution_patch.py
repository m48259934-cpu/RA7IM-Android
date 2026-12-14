from pathlib import Path

engine = Path("engine/runtime/execution_engine.py")
engine.write_text('''"""Prepare a reviewable command manifest."""
import shlex

def prepare_execution(plan):
    if not isinstance(plan, dict) or plan.get("ok") is not True:
        return {"ok": False, "status": "invalid_plan",
                "execution_ready": False, "commands_executable": False}
    if plan.get("status") != "ready_for_review":
        return {"ok": True, "status": "blocked",
                "execution_ready": False, "commands_executable": False}

    stages = plan.get("stages")
    commands = plan.get("commands")
    if not isinstance(stages, list) or not stages or len(stages) > 100:
        return {"ok": True, "status": "needs_stage_definition",
                "reasons": ["No valid documented stages."],
                "execution_ready": False, "commands_executable": False}
    if not isinstance(commands, list) or not commands or len(commands) > 30:
        return {"ok": True, "status": "needs_commands",
                "reasons": ["No direct documented commands were found."],
                "execution_ready": False, "commands_executable": False}

    manifest = []
    forbidden = set(";&|><`$")
    blocked = {"sh", "bash", "dash", "zsh", "fish", "busybox", "su", "sudo"}
    try:
        for i, item in enumerate(commands, 1):
            raw = item.get("command") if isinstance(item, dict) else None
            if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000:
                raise ValueError(f"Invalid command {i}")
            if "\\n" in raw or "\\r" in raw or any(c in forbidden for c in raw):
                raise ValueError(f"Unsupported shell syntax in command {i}")
            argv = shlex.split(raw)
            if not argv or len(argv) > 80 or argv[0].rsplit("/", 1)[-1].lower() in blocked:
                raise ValueError(f"Unsupported executable in command {i}")
            manifest.append({
                "order": i, "command": raw, "argv": argv,
                "source": str(item.get("source", ""))[:500],
                "line": item.get("line"), "cwd": "skill", "timeout": 300
            })
    except (ValueError, TypeError) as exc:
        return {"ok": True, "status": "unsupported_commands",
                "reasons": [str(exc)], "execution_ready": False,
                "commands_executable": False}

    normalized = []
    for i, stage in enumerate(stages, 1):
        if not isinstance(stage, dict) or not str(stage.get("title", "")).strip():
            return {"ok": True, "status": "invalid_stages",
                    "execution_ready": False, "commands_executable": False}
        normalized.append({
            "stage_id": f"stage_{i:03d}", "order": i,
            "title": str(stage["title"])[:300],
            "source": str(stage.get("source", ""))[:500],
            "line": stage.get("line"), "status": "queued", "executed": False
        })

    return {
        "ok": True, "status": "ready", "stages": normalized,
        "stage_count": len(normalized), "command_count": len(manifest),
        "execution_manifest": manifest,
        "execution_ready": True, "commands_executable": True,
        "execution_authorized": False, "executed_skill_code": False,
        "commands_executed": False, "installed_anything": False
    }

def execute(*args, **kwargs):
    raise PermissionError("Use the task approval execution route.")
''', encoding="utf-8")

controller = Path("engine/runtime/execution_controller.py")
src = controller.read_text(encoding="utf-8")
if "def record_execution_result(" not in src:
    anchor = "    def get_task(self, task_id):"
    if anchor not in src:
        raise SystemExit("Controller insertion point not found")
    method = '''    def record_execution_result(self, task_id, result):
        if not isinstance(result, dict):
            raise ValueError("Invalid execution result")
        with self._lock:
            task = self._get_task(task_id)
            task["execution_result"] = deepcopy(result)
            task["executed_skill_code"] = bool(result.get("commands_executed"))
            self._event(task, "execution_result_recorded", {
                "commands_executed": task["executed_skill_code"],
                "success": bool(result.get("ok")),
            })
            self._persist_task(task)
            return deepcopy(task)

'''
    controller.write_text(src.replace(anchor, method + anchor, 1), encoding="utf-8")

server = Path("assistant/server.py")
src = server.read_text(encoding="utf-8")

# Insert workspace preparation immediately before planning.
needle = '            controller.transition(task_id, "planning")'
pos = src.find(needle, src.find("def create_execution_task"))
if pos < 0:
    raise SystemExit("Planning insertion point not found")
if "workspace_info = prepare_workspace(" not in src:
    src = src[:pos] + '''            from engine.runtime.skill_workspace import prepare_workspace
            workspace_info = prepare_workspace(
                skill_id.strip(), task_id, attachments
            )
''' + src[pos:]

# Put analyzed commands and workspace into the plan before preparation.
needle = "            execution_preparation = prepare_execution(plan)"
if needle not in src:
    raise SystemExit("prepare_execution call not found")
if 'plan["commands"] = analysis.get("commands", [])' not in src:
    src = src.replace(needle, '''            plan["commands"] = analysis.get("commands", [])
            plan["workspace"] = workspace_info
''' + needle, 1)

# Approval now executes the fixed manifest after explicit approval.
start = src.find("    def approve_execution_task(self):")
end = src.find("    def do_POST(self):", start)
if start < 0 or end < 0:
    raise SystemExit("Approval handler boundaries not found")

route = '''    def approve_execution_task(self):
        parts = urlsplit(self.path).path.strip("/").split("/")
        if len(parts) != 4 or parts[:2] != ["api", "tasks"] or parts[3] != "approve":
            return self.send_json(404, {"ok": False, "error": "Not found"})
        task_id = parts[2]
        try:
            if uuid.UUID(task_id).hex != task_id:
                return self.send_json(404, {"ok": False, "error": "Task not found"})
            if self.headers.get("Origin") not in (None, "", "null"):
                return self.send_json(403, {"ok": False, "error": "Local approval required"})
            length = self.get_content_length()
            if length is None or length < 1 or length > 10000:
                return self.send_json(400, {"ok": False, "error": "Invalid request size"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or payload.get("approved") is not True:
                return self.send_json(400, {"ok": False, "error": "Explicit approval required"})

            task = controller.approve_task(task_id, True)
            controller.transition(task_id, "running")
            from engine.runtime.execution_runner import run_skill_command
            manifest = (task.get("plan") or {}).get("execution_preparation", {}).get("execution_manifest")
            if not isinstance(manifest, list) or not manifest:
                raise ValueError("Execution manifest is missing")

            results = []
            success = True
            for item in manifest:
                result = run_skill_command(
                    task_id, item["argv"], cwd=item.get("cwd", "skill"),
                    timeout=item.get("timeout", 300)
                )
                results.append({
                    "order": item["order"], "command": item["command"],
                    "source": item.get("source"), "line": item.get("line"),
                    "ok": bool(result.get("ok")),
                    "returncode": result.get("returncode"),
                    "stdout": str(result.get("stdout", ""))[:12000],
                    "stderr": str(result.get("stderr", ""))[:12000],
                    "error": result.get("error")
                })
                if not result.get("ok"):
                    success = False
                    break

            execution_result = {
                "ok": success, "commands_total": len(manifest),
                "commands_run": len(results), "commands_executed": bool(results),
                "results": results
            }
            controller.transition(task_id, "verifying")
            controller.record_execution_result(task_id, execution_result)
            if success and len(results) == len(manifest):
                controller.transition(task_id, "completed")
            else:
                controller.transition(task_id, "failed")
            task = controller.get_task(task_id)
            return self.send_json(200 if success else 409, {
                "ok": success, "task": task, "execution_started": True,
                "execution_result": execution_result
            })
        except KeyError:
            return self.send_json(404, {"ok": False, "error": "Task not found"})
        except (ValueError, PermissionError) as exc:
            return self.send_json(409, {"ok": False, "error": str(exc)})
        except Exception as exc:
            print("[RA7IM] Task execution error:", repr(exc))
            try:
                task = controller.get_task(task_id)
                if task.get("state") in {"running", "verifying"}:
                    controller.transition(task_id, "failed", {"reason": str(exc)[:500]})
            except Exception:
                pass
            return self.send_json(500, {"ok": False, "error": "Task execution failed"})

'''
src = src[:start] + route + src[end:]
server.write_text(src, encoding="utf-8")
print("PATCH_APPLIED")
