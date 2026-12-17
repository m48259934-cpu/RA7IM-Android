"""Prepare a reviewable command manifest."""
import shlex
from pathlib import Path, PurePosixPath

FORBIDDEN_SHELL_CHARS = {";", "&", "|", "<", "`", "$", "\\", "\n", "\r"}


def _parse_command(raw):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000:
        raise ValueError("Invalid command")
    if any(char in raw for char in FORBIDDEN_SHELL_CHARS):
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


WORKSPACE_PATH_FLAGS = {
    "--audio": "inputs",
    "--voice": "inputs",
    "--input": "inputs",
    "--words": "work",
    "--script": "work",
    "--story": "work",
    "--stills": "work",
}
OUTPUT_PATH_FLAGS = {"--out", "--output", "--video"}
AUDIO_INPUT_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
VIDEO_OUTPUT_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
WORK_FILE_SUFFIXES = {".txt", ".json", ".csv", ".md", ".jpg", ".jpeg", ".png", ".webp", ".xml", ".yaml", ".yml"}


def _map_workspace_file(value, directory, skill_root, attachments):
    path = PurePosixPath(value)
    if path.is_absolute() or value in {"", ".", ".."}:
        return value, None
    # Skill commands run with cwd=workspace/skill. Lift explicit workspace
    # paths (including nested preview paths) to the task workspace.
    if (
        len(path.parts) >= 2
        and path.parts[0] in {"inputs", "work", "outputs"}
        and all(part not in {"", ".", ".."} and not part.startswith(".") for part in path.parts)
    ):
        mapped = "../" + path.as_posix()
        return mapped, {"from": value, "to": mapped}
    if len(path.parts) != 1:
        return value, None
    if any(char in value for char in ("/", "\\\\")) or value.startswith("."):
        return value, None
    if (skill_root / value).is_file():
        return value, None

    attachment_names = {
        str(item.get("name", "")).casefold(): item
        for item in attachments if isinstance(item, dict) and item.get("name")
    }
    selected = attachment_names.get(value.casefold())
    if selected is not None:
        target_directory = "inputs"
        target_name = str(selected["name"])
    elif path.suffix.lower() in AUDIO_INPUT_SUFFIXES:
        audio_items = [
            item for item in attachments
            if isinstance(item, dict) and item.get("type") == "audio"
            and isinstance(item.get("name"), str) and item["name"]
        ]
        if len(audio_items) == 1:
            target_directory = "inputs"
            target_name = audio_items[0]["name"]
        else:
            target_directory = directory or "inputs"
            target_name = value
    else:
        target_directory = directory or (
            "outputs" if path.suffix.lower() in VIDEO_OUTPUT_SUFFIXES else
            "work" if path.suffix.lower() in WORK_FILE_SUFFIXES else None
        )
        target_name = value

    if target_directory not in {"inputs", "work", "outputs"} or not target_name:
        return value, None
    return "../" + target_directory + "/" + target_name, {
        "from": value, "to": "../" + target_directory + "/" + target_name
    }


def _output_flag_directory(flag, value):
    path = PurePosixPath(value)
    if path.parts and path.parts[0] in {"inputs", "work", "outputs"}:
        return path.parts[0]
    suffix = path.suffix.lower()
    if suffix in VIDEO_OUTPUT_SUFFIXES:
        return "outputs"
    if suffix in WORK_FILE_SUFFIXES:
        return "work"
    return "outputs"


def map_workspace_command_paths(plan, workspace):
    """Map documented bare file names into the isolated task workspace layout.

    Executable and skill-relative paths remain unchanged. The mapped commands
    are stored in the reviewed plan so the user approves the exact paths that
    the runner will execute.
    """
    if not isinstance(plan, dict):
        raise ValueError("Execution plan is missing")
    root = Path(workspace).resolve(strict=True)
    skill_root = root / "skill"
    if not skill_root.is_dir() or skill_root.is_symlink():
        raise ValueError("Task skill directory is missing or unsafe")
    workspace_info = plan.get("workspace")
    attachments = (
        workspace_info.get("attachments", [])
        if isinstance(workspace_info, dict) else []
    )
    if not isinstance(attachments, list):
        attachments = []

    commands = plan.get("commands")
    if not isinstance(commands, list):
        return {"mapped_commands": 0, "mappings": []}

    total_mapped = 0
    all_mappings = []
    for item in commands:
        if not isinstance(item, dict) or item.get("category") != "production_candidate":
            continue
        raw = item.get("command")
        if not isinstance(raw, str) or not raw.strip():
            continue
        if any(char in raw for char in FORBIDDEN_SHELL_CHARS):
            continue
        if raw.count(">") > 1:
            continue

        command_text = raw
        redirect_text = None
        if ">" in raw:
            command_text, redirect_text = raw.split(">", 1)
            if command_text.rstrip().endswith("2"):
                continue
        try:
            argv = shlex.split(command_text)
        except ValueError:
            continue
        if not argv:
            continue

        mappings = []
        mapped_argv = []
        expected_directory = None
        expected_flag = None
        for token in argv:
            if token in WORKSPACE_PATH_FLAGS or token in OUTPUT_PATH_FLAGS:
                mapped_argv.append(token)
                expected_flag = token
                expected_directory = WORKSPACE_PATH_FLAGS.get(token, "outputs")
                continue
            if expected_directory is not None:
                directory = (
                    _output_flag_directory(expected_flag, token)
                    if expected_flag in OUTPUT_PATH_FLAGS else expected_directory
                )
                mapped, evidence = _map_workspace_file(
                    token, directory, skill_root, attachments
                )
                mapped_argv.append(mapped)
                if evidence:
                    mappings.append(evidence)
                expected_directory = None
                expected_flag = None
                continue
            if token.startswith("--") and "=" in token:
                flag, value = token.split("=", 1)
                directory = WORKSPACE_PATH_FLAGS.get(flag)
                if flag in OUTPUT_PATH_FLAGS:
                    directory = _output_flag_directory(flag, value)
                if directory:
                    mapped, evidence = _map_workspace_file(
                        value, directory, skill_root, attachments
                    )
                    mapped_argv.append(flag + "=" + mapped)
                    if evidence:
                        mappings.append(evidence)
                    continue
            mapped, evidence = _map_workspace_file(
                token, None, skill_root, attachments
            )
            mapped_argv.append(mapped)
            if evidence:
                mappings.append(evidence)

        mapped_redirect = None
        if redirect_text is not None:
            try:
                targets = shlex.split(redirect_text)
            except ValueError:
                targets = []
            if len(targets) == 1:
                target = targets[0]
                suffix = PurePosixPath(target).suffix.lower()
                redirect_directory = (
                    "outputs" if suffix in VIDEO_OUTPUT_SUFFIXES else "work"
                )
                mapped_redirect, evidence = _map_workspace_file(
                    target, redirect_directory, skill_root, attachments
                )
                if evidence:
                    mappings.append(evidence)

        mapped_command = shlex.join(mapped_argv)
        if redirect_text is not None:
            if mapped_redirect is None:
                continue
            mapped_command += " > " + shlex.quote(mapped_redirect)

        if mapped_command != raw:
            item["documented_command"] = item.get("documented_command", raw)
            item["command"] = mapped_command
            item["path_mappings"] = mappings
            total_mapped += 1
            all_mappings.append({
                "stage_id": item.get("stage_id"),
                "original_command": raw,
                "mapped_command": mapped_command,
                "mappings": mappings,
            })

    return {"mapped_commands": total_mapped, "mappings": all_mappings}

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
    if not isinstance(commands, list):
        return {"ok": True, "status": "invalid_commands",
                "reasons": ["The documented command list is invalid."],
                "execution_ready": False, "commands_executable": False}

    agent_only = len(commands) == 0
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
    if not production_commands and not agent_only:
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
        "execution_ready": True,
        "commands_executable": bool(manifest),
        "agent_actions_supported": agent_only,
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
    if not isinstance(manifest, list) or len(manifest) > 30:
        raise ValueError("Execution manifest is invalid")
    if not isinstance(commands, list):
        raise ValueError("Reviewed command list is invalid")
    if (
        not manifest and not commands
        and preparation.get("agent_actions_supported") is True
        and preparation.get("execution_ready") is True
        and preparation.get("commands_executable") is False
    ):
        stages = preparation.get("stages")
        if not isinstance(stages, list) or not stages:
            raise ValueError("Prepared agent-action stages are missing")
        stage_ids = [
            item.get("stage_id") for item in stages if isinstance(item, dict)
        ]
        if (
            len(stage_ids) != len(stages)
            or any(not isinstance(item, str) or not item for item in stage_ids)
            or len(stage_ids) != len(set(stage_ids))
        ):
            raise ValueError("Prepared agent-action stage identities are invalid")
        return {"ok": True, "commands": 0, "stages": len(stages), "agent_actions_supported": True}
    if not manifest:
        raise ValueError("Execution manifest is empty")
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
