"""Stage-aware execution orchestration. Importing this module never executes commands."""


def execute_manifest_by_stage(task_id, plan, controller, runner, workspace, snapshotter):
    """Execute reviewed commands in documented stage order and persist progress.

    The caller must validate the reviewed manifest and obtain explicit approval
    before invoking this function. Empty/documentation-only stages are left
    queued; a later stage that explicitly depends on one will remain blocked by
    the controller's dependency gate.
    """
    if not isinstance(plan, dict):
        raise ValueError("Execution plan is missing")
    preparation = plan.get("execution_preparation")
    if not isinstance(preparation, dict):
        raise ValueError("Execution preparation is missing")
    stages = preparation.get("stages")
    manifest = preparation.get("execution_manifest")
    if not isinstance(stages, list) or not isinstance(manifest, list) or not manifest:
        raise ValueError("Execution stages or manifest are missing")

    stage_ids = [
        stage.get("stage_id") for stage in stages
        if isinstance(stage, dict)
    ]
    if len(stage_ids) != len(stages) or len(set(stage_ids)) != len(stage_ids):
        raise ValueError("Execution stage identities are invalid")
    stage_order = {stage_id: index for index, stage_id in enumerate(stage_ids)}

    grouped = {stage_id: [] for stage_id in stage_ids}
    last_stage_order = -1
    for index, item in enumerate(manifest, 1):
        if not isinstance(item, dict) or item.get("order") != index:
            raise ValueError("Execution manifest order is invalid")
        stage_id = item.get("stage_id")
        if stage_id not in grouped:
            raise ValueError("Execution command references an unknown stage")
        current_order = stage_order[stage_id]
        if current_order < last_stage_order:
            raise ValueError("Commands are not ordered by their documented stages")
        last_stage_order = current_order
        grouped[stage_id].append(item)

    results = []
    success = True
    for stage in stages:
        stage_id = stage["stage_id"]
        items = grouped[stage_id]
        if not items:
            continue

        controller.record_stage_started(task_id, stage_id)
        stage_results = []
        stage_ok = True
        for item in items:
            controller.record_command_started(task_id, item)
            try:
                runner_kwargs = {
                    "cwd": item.get("cwd", "skill"),
                    "timeout": item.get("timeout", 300),
                }
                if item.get("stdout_path") is not None:
                    runner_kwargs["stdout_path"] = item["stdout_path"]
                result = runner(task_id, item["argv"], **runner_kwargs)
            except Exception as exc:
                result = {
                    "ok": False, "returncode": None,
                    "error": "Runner raised " + type(exc).__name__ + ": " + str(exc)[:300],
                }
            if not isinstance(result, dict):
                result = {"ok": False, "error": "Runner returned an invalid result"}
            controller.record_command_result(task_id, item.get("order"), result)
            safe_result = {
                "order": item["order"], "command": item["command"],
                "source": item.get("source"), "line": item.get("line"),
                "stage_id": stage_id, "ok": bool(result.get("ok")),
                "returncode": result.get("returncode"),
                "stdout": str(result.get("stdout", ""))[:12000],
                "stderr": str(result.get("stderr", ""))[:12000],
                "error": result.get("error"),
            }
            results.append(safe_result)
            stage_results.append(safe_result)
            if not result.get("ok"):
                stage_ok = False
                success = False
                break

        controller.record_stage_result(task_id, stage_id, {
            "ok": stage_ok,
            "summary": (
                f"{len(stage_results)} command(s) completed successfully"
                if stage_ok else "A command in this stage failed"
            ),
        })

        if stage_ok:
            workspace_report = snapshotter(workspace)
            passed = isinstance(workspace_report, dict) and workspace_report.get("ok") is True
            evidence = (
                "Stage commands succeeded and workspace integrity scan passed"
                if passed else "Workspace integrity scan failed after this stage"
            )
            controller.record_stage_verification(task_id, stage_id, {
                "passed": passed, "summary": evidence,
            })
            if not passed:
                success = False
                break
        else:
            break

    return {
        "ok": success,
        "commands_total": len(manifest),
        "commands_run": len(results),
        "commands_executed": bool(results),
        "results": results,
    }



def execute_single_stage(
    task_id, plan, stage_id, controller, runner, workspace, snapshotter
):
    """Execute exactly one approved manifest stage and return control to the agent."""
    if not isinstance(plan, dict):
        raise ValueError("Execution plan is missing")

    preparation = plan.get("execution_preparation")
    if not isinstance(preparation, dict):
        raise ValueError("Execution preparation is missing")

    stages = preparation.get("stages")
    manifest = preparation.get("execution_manifest")
    if not isinstance(stages, list) or not isinstance(manifest, list):
        raise ValueError("Execution stages or manifest are missing")

    stage_ids = [
        item.get("stage_id") for item in stages if isinstance(item, dict)
    ]
    if len(stage_ids) != len(stages) or len(set(stage_ids)) != len(stage_ids):
        raise ValueError("Execution stage identities are invalid")
    if stage_id not in stage_ids:
        raise ValueError("Unknown execution stage")

    grouped = {key: [] for key in stage_ids}
    last_order = -1
    for index, item in enumerate(manifest, 1):
        if not isinstance(item, dict) or item.get("order") != index:
            raise ValueError("Execution manifest order is invalid")
        current = item.get("stage_id")
        if current not in grouped:
            raise ValueError("Execution command references an unknown stage")
        current_order = stage_ids.index(current)
        if current_order < last_order:
            raise ValueError("Commands are not ordered by documented stages")
        last_order = current_order
        grouped[current].append(item)

    items = grouped[stage_id]
    if not items:
        # A clean workspace is not evidence that a stage was performed.
        # Conversational or artifact-authoring stages need their own explicit
        # agent-action workflow; they must never be marked verified here.
        return {
            "ok": False,
            "stage_id": stage_id,
            "commands_run": 0,
            "results": [],
            "verification": {
                "passed": False,
                "summary": (
                    "Stage has no approved executable commands; "
                    "no work was performed and the stage remains unverified."
                ),
            },
            "status": "requires_agent_action",
            "message": "This stage requires an explicit agent-action workflow.",
        }
    controller.record_stage_started(task_id, stage_id)
    results = []
    stage_ok = True

    for item in items:
        controller.record_command_started(task_id, item)
        try:
            runner_kwargs = {
                "cwd": item.get("cwd", "skill"),
                "timeout": item.get("timeout", 300),
            }
            if item.get("stdout_path") is not None:
                runner_kwargs["stdout_path"] = item["stdout_path"]
            result = runner(task_id, item["argv"], **runner_kwargs)
        except Exception as exc:
            result = {
                "ok": False, "returncode": None,
                "error": "Runner raised " + type(exc).__name__ + ": " + str(exc)[:300],
            }
        if not isinstance(result, dict):
            result = {"ok": False, "error": "Runner returned an invalid result"}

        controller.record_command_result(task_id, item["order"], result)
        safe_result = {
            "order": item["order"],
            "stage_id": stage_id,
            "command": item.get("command"),
            "ok": result.get("ok") is True,
            "returncode": result.get("returncode"),
            "stdout": str(result.get("stdout", ""))[:12000],
            "stderr": str(result.get("stderr", ""))[:12000],
            "error": result.get("error"),
        }
        results.append(safe_result)

        if result.get("ok") is not True:
            stage_ok = False
            break

    controller.record_stage_result(task_id, stage_id, {
        "ok": stage_ok,
        "summary": (
            f"{len(results)} command(s) completed"
            if stage_ok else "A command in this stage failed"
        ),
    })

    verification = {"passed": False, "summary": "Stage execution failed; verification was not run"}
    if stage_ok:
        try:
            report = snapshotter(workspace)
            passed = isinstance(report, dict) and report.get("ok") is True
            verification = {
                "passed": passed,
                "summary": (
                    "Stage commands succeeded and workspace integrity scan passed"
                    if passed else "Workspace integrity scan failed after this stage"
                ),
            }
        except Exception as exc:
            verification = {
                "passed": False,
                "summary": "Workspace verification raised " + type(exc).__name__ + ": " + str(exc)[:300],
            }
        controller.record_stage_verification(task_id, stage_id, verification)

    return {
        "ok": stage_ok and verification["passed"],
        "stage_id": stage_id,
        "commands_run": len(results),
        "results": results,
        "verification": verification,
    }


def complete_agent_stage(
    task_id, plan, stage_id, summary, artifacts, controller, workspace, snapshotter
):
    """Record and verify one approved non-command stage performed by the agent.

    This never launches a process. Any declared artifacts must already exist
    inside the task's work/ or outputs/ directory.
    """
    from pathlib import Path, PurePosixPath

    if not isinstance(plan, dict):
        raise ValueError("Execution plan is missing")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 4000:
        raise ValueError("Agent stage summary must be non-empty text of at most 4000 characters")
    if artifacts is None:
        artifacts = []
    if not isinstance(artifacts, list) or len(artifacts) > 20:
        raise ValueError("Agent stage artifacts must be a list of at most 20 paths")

    preparation = plan.get("execution_preparation")
    if not isinstance(preparation, dict):
        raise ValueError("Execution preparation is missing")
    stages = preparation.get("stages")
    manifest = preparation.get("execution_manifest")
    if not isinstance(stages, list) or not isinstance(manifest, list):
        raise ValueError("Execution stages or manifest are missing")
    matches = [
        item for item in stages
        if isinstance(item, dict) and item.get("stage_id") == stage_id
    ]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous agent stage")
    if any(isinstance(item, dict) and item.get("stage_id") == stage_id for item in manifest):
        raise PermissionError("This stage has approved commands; use execute_skill_stage")

    root = Path(workspace).resolve(strict=True)
    checked_artifacts = []
    for raw in artifacts:
        if not isinstance(raw, str) or not raw or len(raw) > 1000:
            raise ValueError("Invalid agent stage artifact path")
        relative = PurePosixPath(raw)
        if (
            relative.is_absolute() or len(relative.parts) < 2
            or relative.parts[0] not in {"work", "outputs"}
            or any(part in {"", ".", ".."} or part.startswith(".") for part in relative.parts)
        ):
            raise ValueError("Agent artifacts must be inside work/ or outputs/")
        candidate = root.joinpath(*relative.parts)
        if any(part.is_symlink() for part in [candidate, *candidate.parents] if part != root.parent):
            raise ValueError("Agent stage artifact may not use symlinks")
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError) as exc:
            raise ValueError("Agent stage artifact does not exist in the task workspace") from exc
        if not resolved.is_file() or resolved.stat().st_size <= 0:
            raise ValueError("Agent stage artifact must be a non-empty file")
        checked_artifacts.append(relative.as_posix())

    task = controller.get_task(task_id)
    if task.get("execution_authorized") is not True:
        raise PermissionError("Explicit user approval is required")
    if task.get("state") == "approved":
        controller.transition(task_id, "running")
    elif task.get("state") != "running":
        raise PermissionError("Task is not in an executable state")

    controller.record_stage_started(task_id, stage_id)
    controller.record_stage_result(task_id, stage_id, {
        "ok": True, "summary": summary.strip(), "artifacts": checked_artifacts,
    })
    try:
        workspace_report = snapshotter(workspace)
        passed = isinstance(workspace_report, dict) and workspace_report.get("ok") is True
        verification = {
            "passed": passed,
            "summary": (
                "Agent action recorded; declared artifacts exist and workspace integrity passed."
                if passed else "Workspace integrity verification failed after agent action."
            ),
        }
    except Exception as exc:
        verification = {
            "passed": False,
            "summary": "Workspace verification raised " + type(exc).__name__ + ": " + str(exc)[:300],
        }
    controller.record_stage_verification(task_id, stage_id, verification)
    updated = controller.get_task(task_id)
    return {
        "ok": verification["passed"],
        "task_id": task_id,
        "stage_id": stage_id,
        "task_state": updated.get("state"),
        "stage_progress": updated.get("stage_progress", []),
        "verification": verification,
        "commands_executed": False,
        "artifacts": checked_artifacts,
    }
