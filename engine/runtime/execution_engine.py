"""Prepare a reviewable command manifest."""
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
    allowed_stage_ids = {
        f"stage_{index:03d}"
        for index, stage in enumerate(stages, 1)
        if isinstance(stage, dict)
    }
    forbidden = set(";&|><`$")
    blocked = {"sh", "bash", "dash", "zsh", "fish", "busybox", "su", "sudo"}
    try:
        for i, item in enumerate(commands, 1):
            raw = item.get("command") if isinstance(item, dict) else None
            if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000:
                raise ValueError(f"Invalid command {i}")
            if item.get("category") != "production_candidate":
                raise ValueError(f"Command {i} is not classified as a production candidate")
            stage_id = item.get("stage_id")
            if not isinstance(stage_id, str) or stage_id not in allowed_stage_ids:
                raise ValueError(f"Command {i} is not mapped to a documented stage")
            if "\n" in raw or "\r" in raw or any(c in forbidden for c in raw):
                raise ValueError(f"Unsupported shell syntax in command {i}")
            argv = shlex.split(raw)
            if not argv or len(argv) > 80 or argv[0].rsplit("/", 1)[-1].lower() in blocked:
                raise ValueError(f"Unsupported executable in command {i}")
            manifest.append({
                "order": i, "command": raw, "argv": argv,
                "source": str(item.get("source", ""))[:500],
                "line": item.get("line"), "stage_id": stage_id,
                "category": item.get("category"),
                "cwd": "skill", "timeout": 300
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


def resolve_skill_command_templates(plan, workspace_info):
    """Resolve only documented audio/video placeholders for an attached audio task."""
    from pathlib import PurePosixPath

    if not isinstance(plan, dict) or not isinstance(workspace_info, dict):
        raise ValueError("A valid plan and workspace are required")
    attachments = workspace_info.get("attachments")
    if not isinstance(attachments, list):
        raise ValueError("Task attachments are missing")
    audio = [
        item for item in attachments
        if isinstance(item, dict)
        and isinstance(item.get("path"), str)
        and item["path"].startswith("inputs/")
    ]
    if len(audio) != 1:
        raise ValueError("This video skill requires exactly one attached audio file")
    audio_path = PurePosixPath(audio[0]["path"])
    if (
        audio_path.is_absolute()
        or any(part in ("", ".", "..") for part in audio_path.parts)
        or len(audio_path.parts) != 2
    ):
        raise ValueError("Attached audio path is invalid")
    resolved_audio = "../" + audio_path.as_posix()
    commands = plan.get("commands")
    if not isinstance(commands, list):
        raise ValueError("Skill command list is missing")
    for item in commands:
        if not isinstance(item, dict) or not isinstance(item.get("command"), str):
            raise ValueError("Invalid skill command template")
        original = item["command"]
        command = original.replace("<audio>", resolved_audio)
        command = command.replace("<name>.mp4", "../outputs/video.mp4")
        if "<" in command or ">" in command:
            raise ValueError("Unresolved command placeholder requires review")
        item["command"] = command
        item["template_source"] = original[:2000]
    return {
        "ok": True,
        "audio_path": audio_path.as_posix(),
        "output_path": "outputs/video.mp4",
        "resolved_commands": len(commands),
    }


def execute(*args, **kwargs):
    raise PermissionError("Use the task approval execution route.")


def validate_execution_manifest(plan):
    """Validate the stored manifest against the reviewed plan before approval.

    This is a pure validation function: it never runs commands.
    """
    import shlex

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
    if not isinstance(commands, list) or len(commands) != len(manifest):
        raise ValueError("Manifest does not match the reviewed command list")
    if not isinstance(stages, list) or not stages:
        raise ValueError("Prepared stages are missing")

    stage_ids = {
        item.get("stage_id") for item in stages
        if isinstance(item, dict) and isinstance(item.get("stage_id"), str)
    }
    if len(stage_ids) != len(stages):
        raise ValueError("Prepared stage identities are invalid")

    forbidden = set(";&|><`$\n\r")
    blocked = {"sh", "bash", "dash", "zsh", "fish", "busybox", "su", "sudo"}
    seen_orders = set()
    for index, (entry, reviewed) in enumerate(zip(manifest, commands), 1):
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
        if any(char in raw for char in forbidden):
            raise ValueError(f"Command {index} contains unsupported shell syntax")
        try:
            argv = shlex.split(raw)
        except ValueError as exc:
            raise ValueError(f"Command {index} cannot be parsed") from exc
        if not argv or entry.get("argv") != argv:
            raise ValueError(f"Manifest argv {index} differs from reviewed command")
        if argv[0].rsplit("/", 1)[-1].lower() in blocked:
            raise ValueError(f"Command {index} uses a blocked shell executable")
        if entry.get("cwd") != "skill":
            raise ValueError(f"Command {index} has an invalid working directory")
        timeout = entry.get("timeout")
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 300:
            raise ValueError(f"Command {index} has an invalid timeout")
    return {"ok": True, "commands": len(manifest), "stages": len(stages)}
