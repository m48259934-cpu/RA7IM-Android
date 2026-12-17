"""Prepare a reviewable command manifest."""
import shlex
from pathlib import PurePosixPath


def _parse_command(raw):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000:
        raise ValueError("Invalid command")
    if any(char in raw for char in ";&|<`$\\\n\r"):
        raise ValueError("Unsupported shell syntax")
    if raw.count(">") > 1:
        raise ValueError("Only one stdout redirection is supported")
    stdout_path = None
    command_text = raw
    if ">" in raw:
        command_text, target_text = raw.split(">", 1)
        if target_text.startswith(">") or (command_text.endswith("2") and (len(command_text) == 1 or command_text[-2].isspace())):
            raise ValueError("Unsupported redirection")
        targets = shlex.split(target_text)
        if len(targets) != 1:
            raise ValueError("stdout redirection requires one target")
        target = PurePosixPath(targets[0])
        if (target.is_absolute() or len(target.parts) != 3
                or target.parts[0] != ".."
                or target.parts[1] not in {"work", "outputs"}
                or target.parts[2].startswith(".")
                or not all(ch.isalnum() or ch in "._-" for ch in target.parts[2])):
            raise ValueError("stdout target must be ../work/name or ../outputs/name")
        stdout_path = target.parts[1] + "/" + target.parts[2]
    argv = shlex.split(command_text)
    if not argv or len(argv) > 80:
        raise ValueError("Invalid command arguments")
    return argv, stdout_path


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
    if not isinstance(commands, list) or not commands:
        return {"ok": True, "status": "needs_commands",
                "reasons": ["No direct documented commands were found."],
                "execution_ready": False, "commands_executable": False}

    production_commands = [
        item for item in commands
        if isinstance(item, dict)
        and item.get("category") == "production_candidate"
    ]
    excluded_commands = [
        item for item in commands
        if not isinstance(item, dict)
        or item.get("category") != "production_candidate"
    ]
    if not production_commands:
        return {"ok": True, "status": "unsupported_commands",
                "reasons": ["No commands were approved as production candidates."],
                "execution_ready": False, "commands_executable": False}
    if len(production_commands) > 30:
        return {"ok": True, "status": "unsupported_commands",
                "reasons": ["The production command count exceeds the allowed limit."],
                "execution_ready": False, "commands_executable": False}

    manifest = []
    allowed_stage_ids = {
        f"stage_{index:03d}"
        for index, stage in enumerate(stages, 1)
        if isinstance(stage, dict)
    }
    blocked = {"sh", "bash", "dash", "zsh", "fish", "busybox", "su", "sudo"}
    try:
        for i, item in enumerate(production_commands, 1):
            raw = item.get("command") if isinstance(item, dict) else None
            if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000:
                raise ValueError(f"Invalid command {i}")
            if item.get("category") != "production_candidate":
                raise ValueError(f"Command {i} is not classified as a production candidate")
            stage_id = item.get("stage_id")
            if not isinstance(stage_id, str) or stage_id not in allowed_stage_ids:
                raise ValueError(f"Command {i} is not mapped to a documented stage")
            argv, stdout_path = _parse_command(raw)
            if not argv or len(argv) > 80 or argv[0].rsplit("/", 1)[-1].lower() in blocked:
                raise ValueError(f"Unsupported executable in command {i}")
            manifest.append({
                "order": i, "command": raw, "argv": argv,
                "source": str(item.get("source", ""))[:500],
                "line": item.get("line"), "stage_id": stage_id,
                "category": item.get("category"),
                "cwd": "skill", "timeout": 300, "stdout_path": stdout_path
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
        "excluded_commands": [
            {
                "command": str(item.get("command", ""))[:2000]
                if isinstance(item, dict) else "",
                "category": str(item.get("category", "invalid"))
                if isinstance(item, dict) else "invalid",
                "reason": str(item.get("classification_reason", "Not eligible for production execution"))[:500]
                if isinstance(item, dict) else "Invalid command record",
            }
            for item in excluded_commands
        ],
        "excluded_command_count": len(excluded_commands),
        "execution_ready": True, "commands_executable": True,
        "execution_authorized": False, "executed_skill_code": False,
        "commands_executed": False, "installed_anything": False
    }

def execute(*args, **kwargs):
    raise PermissionError("Use the task approval execution route.")


def validate_execution_manifest(plan):
    """Validate the stored manifest against the reviewed plan before approval.

    This is a pure validation function: it never runs commands.
    """
    if not isinstance(plan, dict):
        raise ValueError("Execution plan is missing")
    preparation = plan.get("execution_preparation")
    if not isinstance(preparation, dict):
        raise ValueError("Execution preparation is missing")
    manifest = preparation.get("execution_manifest")
    commands = plan.get("commands")
    stages = preparation.get("stages")
    if not isinstance(manifest, list) or not manifest or len(manifest) > 30:
        raise ValueError("Execution manifest is empty or invalid")
    if not isinstance(commands, list):
        raise ValueError("Reviewed command list is invalid")
    production_commands = [
        item for item in commands
        if isinstance(item, dict)
        and item.get("category") == "production_candidate"
    ]
    if len(production_commands) != len(manifest):
        raise ValueError("Manifest does not match reviewed production commands")
    if not isinstance(stages, list) or not stages:
        raise ValueError("Prepared stages are missing")

    stage_ids = {
        item.get("stage_id") for item in stages
        if isinstance(item, dict) and isinstance(item.get("stage_id"), str)
    }
    if len(stage_ids) != len(stages):
        raise ValueError("Prepared stage identities are invalid")

    blocked = {"sh", "bash", "dash", "zsh", "fish", "busybox", "su", "sudo"}
    seen_orders = set()
    for index, (entry, reviewed) in enumerate(zip(manifest, production_commands), 1):
        if not isinstance(entry, dict) or not isinstance(reviewed, dict):
            raise ValueError(f"Invalid manifest entry {index}")
        order = entry.get("order")
        if order != index or order in seen_orders:
            raise ValueError("Manifest command order is invalid")
        seen_orders.add(order)
        raw = reviewed.get("command")
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"Reviewed command {index} is invalid")
        if entry.get("command") != raw:
            raise ValueError(f"Manifest command {index} differs from reviewed plan")
        if reviewed.get("category") != "production_candidate":
            raise ValueError(f"Command {index} is not a production candidate")
        stage_id = reviewed.get("stage_id")
        if stage_id not in stage_ids or entry.get("stage_id") != stage_id:
            raise ValueError(f"Command {index} has an invalid stage association")
        if entry.get("category") != "production_candidate":
            raise ValueError(f"Manifest command {index} has an invalid category")
        try:
            argv, stdout_path = _parse_command(raw)
        except ValueError as exc:
            raise ValueError(f"Command {index} cannot be parsed: {exc}") from exc
        if not argv or entry.get("argv") != argv:
            raise ValueError(f"Manifest argv {index} differs from reviewed command")
        if entry.get("stdout_path") != stdout_path:
            raise ValueError(f"Manifest stdout target {index} differs from reviewed command")
        if argv[0].rsplit("/", 1)[-1].lower() in blocked:
            raise ValueError(f"Command {index} uses a blocked shell executable")
        if entry.get("cwd") != "skill":
            raise ValueError(f"Command {index} has an invalid working directory")
        timeout = entry.get("timeout")
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 300:
            raise ValueError(f"Command {index} has an invalid timeout")
    return {"ok": True, "commands": len(manifest), "stages": len(stages)}
