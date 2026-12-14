from pathlib import Path
import shutil
import py_compile

controller = Path("engine/runtime/execution_controller.py")
server = Path("assistant/server.py")

c = controller.read_text(encoding="utf-8")
s = server.read_text(encoding="utf-8")

restore_anchor = '                    if state in INTERRUPTED_STATES:\n'
methods_anchor = '    def record_execution_result(self, task_id, result):\n'
server_anchor = '''            for item in manifest:
                result = run_skill_command(
                    task_id, item["argv"], cwd=item.get("cwd", "skill"),
                    timeout=item.get("timeout", 300)
                )
                results.append({
'''

if c.count(restore_anchor) != 1:
    raise SystemExit("STOP: restore anchor mismatch")
if c.count(methods_anchor) != 1:
    raise SystemExit("STOP: controller anchor mismatch")
if s.count(server_anchor) != 1:
    raise SystemExit("STOP: server anchor mismatch")

for path in (controller, server):
    backup = Path(str(path) + ".bak-execution-progress")
    if backup.exists():
        raise SystemExit(f"STOP: backup already exists: {backup}")

restore_patch = '''                    if state in INTERRUPTED_STATES:
                        progress = task.get("execution_progress", [])
                        if isinstance(progress, list):
                            for entry in progress:
                                if isinstance(entry, dict) and entry.get("status") == "running":
                                    entry["status"] = "unknown"
                                    entry["interrupted_at"] = _now()
                                    events_to_add.append("command_result_unknown_after_restart")

'''
c = c.replace(restore_anchor, restore_patch, 1)

methods = '''    def record_command_started(self, task_id, item):
        if not isinstance(item, dict):
            raise ValueError("Invalid execution manifest item")
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "running":
                raise ValueError("Task is not running")
            progress = task.setdefault("execution_progress", [])
            if not isinstance(progress, list):
                raise ValueError("Invalid execution progress")
            order = item.get("order")
            if any(isinstance(x, dict) and x.get("order") == order for x in progress):
                raise ValueError("Command order already recorded")
            entry = {
                "order": order,
                "command": str(item.get("command", ""))[:2000],
                "source": item.get("source"),
                "line": item.get("line"),
                "status": "running",
                "started_at": _now(),
            }
            progress.append(entry)
            self._event(task, "command_execution_started", {
                "order": order, "command": entry["command"],
            })
            self._persist_task(task)
            return deepcopy(entry)

    def record_command_result(self, task_id, order, result):
        if not isinstance(result, dict):
            raise ValueError("Invalid command result")
        with self._lock:
            task = self._get_task(task_id)
            progress = task.get("execution_progress")
            if not isinstance(progress, list):
                raise ValueError("Execution progress is missing")
            entry = next(
                (x for x in progress
                 if isinstance(x, dict) and x.get("order") == order),
                None
            )
            if entry is None or entry.get("status") != "running":
                raise ValueError("No matching running command")
            entry.update({
                "status": "completed" if result.get("ok") else "failed",
                "ok": bool(result.get("ok")),
                "returncode": result.get("returncode"),
                "stdout": str(result.get("stdout", ""))[:12000],
                "stderr": str(result.get("stderr", ""))[:12000],
                "error": str(result.get("error", ""))[:2000],
                "completed_at": _now(),
            })
            self._event(task, "command_execution_recorded", {
                "order": order, "success": bool(result.get("ok")),
            })
            self._persist_task(task)
            return deepcopy(entry)

'''
c = c.replace(methods_anchor, methods + methods_anchor, 1)

server_patch = '''            for item in manifest:
                controller.record_command_started(task_id, item)
                result = run_skill_command(
                    task_id, item["argv"], cwd=item.get("cwd", "skill"),
                    timeout=item.get("timeout", 300)
                )
                controller.record_command_result(task_id, item.get("order"), result)
                results.append({
'''
s = s.replace(server_anchor, server_patch, 1)

shutil.copy2(controller, str(controller) + ".bak-execution-progress")
shutil.copy2(server, str(server) + ".bak-execution-progress")

try:
    controller.write_text(c, encoding="utf-8")
    server.write_text(s, encoding="utf-8")
    py_compile.compile(str(controller), doraise=True)
    py_compile.compile(str(server), doraise=True)
except Exception:
    shutil.copy2(str(controller) + ".bak-execution-progress", controller)
    shutil.copy2(str(server) + ".bak-execution-progress", server)
    raise

print("PATCH_APPLIED")
print("BACKUPS_CREATED")
print("SYNTAX_CHECK_PASSED")
