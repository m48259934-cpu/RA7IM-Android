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
                result = runner(
                    task_id, item["argv"], cwd=item.get("cwd", "skill"),
                    timeout=item.get("timeout", 300),
                )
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
            try:
                workspace_report = snapshotter(workspace)
                passed = (
                    isinstance(workspace_report, dict)
                    and workspace_report.get("ok") is True
                )
                evidence = (
                    "Stage commands succeeded and workspace integrity scan passed"
                    if passed else "Workspace integrity scan failed after this stage"
                )
            except Exception as exc:
                passed = False
                evidence = (
                    "Workspace verification raised "
                    + type(exc).__name__ + ": " + str(exc)[:300]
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
    controller.record_stage_started(task_id, stage_id)

    if not items:
        controller.record_stage_result(task_id, stage_id, {
            "ok": True,
            "summary": "Stage contains no executable commands",
        })
        report = snapshotter(workspace)
        passed = isinstance(report, dict) and report.get("ok") is True
        verification = {
            "passed": passed,
            "summary": (
                "Empty stage passed workspace integrity scan"
                if passed else "Workspace integrity scan failed after empty stage"
            ),
        }
        controller.record_stage_verification(task_id, stage_id, verification)
        return {
            "ok": passed,
            "stage_id": stage_id,
            "commands_run": 0,
            "results": [],
            "verification": verification,
            "message": "This stage has no executable commands",
        }
    results = []
    stage_ok = True

    for item in items:
        controller.record_command_started(task_id, item)
        try:
            result = runner(
                task_id,
                item["argv"],
                cwd=item.get("cwd", "skill"),
                timeout=item.get("timeout", 300),
            )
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
