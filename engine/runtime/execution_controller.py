"""Persistent task lifecycle controller. Never executes skill code."""

import json
import sqlite3
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "storage" / "execution_tasks.sqlite3"

STATES = {
    "created", "analyzing", "checking", "planning",
    "review_required", "awaiting_approval", "approved", "ready",
    "running", "verifying", "completed",
    "blocked", "failed", "cancelled",
}

TRANSITIONS = {
    "created": {"analyzing"},
    "analyzing": {"checking"},
    "checking": {"planning"},
    "planning": {"review_required", "awaiting_approval", "blocked"},
    "review_required": {"planning", "blocked", "cancelled"},
    "awaiting_approval": {"approved", "blocked", "cancelled"},
    "ready": {"cancelled"},
    "approved": {"running", "cancelled"},
    "running": {"verifying", "failed", "cancelled"},
    "verifying": {"completed", "failed", "cancelled"},
    "completed": set(),
    "blocked": set(),
    "failed": set(),
    "cancelled": set(),
}

TERMINAL_STATES = {"completed", "blocked", "failed", "cancelled"}

INTERRUPTED_STATES = {
    "created", "analyzing", "checking", "planning",
    "running", "verifying",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


class ExecutionController:
    """Persistent task tracking and approvals without code execution."""

    def __init__(self, db_path=None, recover_interrupted=False):
        self._tasks = {}
        self._persisted_payloads = {}
        self._lock = RLock()
        self._db_path = Path(db_path) if db_path else DB_PATH

        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_database()
        self._restore_tasks(recover_interrupted=recover_interrupted)

    def _connect(self):
        connection = sqlite3.connect(
            str(self._db_path),
            timeout=15,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 15000")
        return connection

    def _initialize_database(self):
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS execution_tasks (
                    task_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_execution_tasks_updated
                ON execution_tasks(updated_at)
            """)

    def _persist_task(self, task):
        """Persist with compare-and-swap so stale workers cannot overwrite newer state."""
        task_id = task["task_id"]
        payload = json.dumps(
            task,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        expected_payload = self._persisted_payloads.get(task_id)

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if expected_payload is None:
                try:
                    db.execute(
                        """
                        INSERT INTO execution_tasks(task_id, payload, updated_at)
                        VALUES (?, ?, ?)
                        """,
                        (task_id, payload, task["updated_at"]),
                    )
                except sqlite3.IntegrityError:
                    row = db.execute(
                        "SELECT payload FROM execution_tasks WHERE task_id = ?",
                        (task_id,),
                    ).fetchone()
                    if row is not None:
                        latest = json.loads(row["payload"])
                        self._tasks[task_id] = latest
                        self._persisted_payloads[task_id] = row["payload"]
                    raise RuntimeError(
                        "Task changed in another worker; reload before retrying."
                    )
            else:
                cursor = db.execute(
                    """
                    UPDATE execution_tasks
                    SET payload = ?, updated_at = ?
                    WHERE task_id = ? AND payload = ?
                    """,
                    (payload, task["updated_at"], task_id, expected_payload),
                )
                if cursor.rowcount != 1:
                    row = db.execute(
                        "SELECT payload FROM execution_tasks WHERE task_id = ?",
                        (task_id,),
                    ).fetchone()
                    if row is not None:
                        latest = json.loads(row["payload"])
                        self._tasks[task_id] = latest
                        self._persisted_payloads[task_id] = row["payload"]
                    raise RuntimeError(
                        "Task changed in another worker; reload before retrying."
                    )

        self._persisted_payloads[task_id] = payload

    def _restore_tasks(self, recover_interrupted=False):
        with self._lock:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT task_id, payload FROM execution_tasks ORDER BY updated_at"
                ).fetchall()

            for row in rows:
                try:
                    task = json.loads(row["payload"])

                    if not isinstance(task, dict):
                        continue

                    task_id = task.get("task_id")
                    state = task.get("state")

                    if (
                        not isinstance(task_id, str)
                        or task_id != row["task_id"]
                        or state not in STATES
                        or not isinstance(task.get("skill_id"), str)
                        or not task["skill_id"].strip()
                        or not isinstance(task.get("events"), list)
                        or not isinstance(task.get("created_at"), str)
                        or not isinstance(task.get("updated_at"), str)
                        or not isinstance(task.get("execution_authorized"), bool)
                        or not isinstance(task.get("executed_skill_code"), bool)
                    ):
                        continue

                    if task.get("plan") is not None and not isinstance(task["plan"], dict):
                        continue

                    if task.get("approval") is not None and not isinstance(task["approval"], dict):
                        continue

                    self._persisted_payloads[task_id] = row["payload"]
                    previous = state
                    changed = False
                    events_to_add = []

                    if not recover_interrupted:
                        self._tasks[task_id] = task
                        continue

                    if state in INTERRUPTED_STATES:
                        progress = task.get("execution_progress", [])
                        if isinstance(progress, list):
                            for entry in progress:
                                if isinstance(entry, dict) and entry.get("status") == "running":
                                    entry["status"] = "unknown"
                                    entry["interrupted_at"] = _now()
                                    events_to_add.append("command_result_unknown_after_restart")

                        stage_progress = task.get("stage_progress", [])
                        if isinstance(stage_progress, list):
                            for stage in stage_progress:
                                if isinstance(stage, dict) and stage.get("status") == "running":
                                    stage["status"] = "unknown"
                                    stage["interrupted_at"] = _now()
                                    stage["unknown_reason"] = (
                                        "Process interrupted; result cannot be determined."
                                    )
                                    events_to_add.append("stage_result_unknown_after_restart")

                        task["state"] = "failed"
                        task["approval"] = None
                        task["execution_authorized"] = False
                        changed = True
                        events_to_add.append("interrupted_after_restart")

                    elif state in {"ready", "approved"}:
                        task["state"] = "awaiting_approval"
                        task["approval"] = None
                        task["execution_authorized"] = False
                        changed = True
                        events_to_add.append(
                            "approval_invalidated_after_restart"
                        )

                    else:
                        if (
                            state == "awaiting_approval"
                            and task.get("approval") is not None
                        ):
                            task["approval"] = None
                            changed = True
                            events_to_add.append(
                                "stale_approval_cleared_after_restart"
                            )

                        if task["execution_authorized"]:
                            task["execution_authorized"] = False
                            changed = True
                            events_to_add.append(
                                "execution_authorization_cleared_after_restart"
                            )

                    if changed:
                        timestamp = _now()
                        task["updated_at"] = timestamp

                        for event_name in events_to_add:
                            task["events"].append({
                                "event": event_name,
                                "state": task["state"],
                                "timestamp": timestamp,
                                "details": {
                                    "previous_state": previous,
                                    "execution_resumed": False,
                                    "approval_required": (
                                        task["state"] == "awaiting_approval"
                                    ),
                                },
                            })

                        self._persist_task(task)

                    self._tasks[task_id] = task

                except (ValueError, TypeError, KeyError, sqlite3.Error):
                    continue

    def _get_task(self, task_id):
        task = self._tasks.get(str(task_id))
        if task is None:
            raise KeyError("Execution task not found.")
        return task

    def _event(self, task, event, details=None):
        task["events"].append({
            "event": event,
            "state": task["state"],
            "timestamp": _now(),
            "details": (
                deepcopy(details)
                if isinstance(details, dict)
                else {}
            ),
        })
        task["updated_at"] = _now()

    def create_task(self, skill_id):
        if not isinstance(skill_id, str) or not skill_id.strip():
            raise ValueError("A valid skill_id is required.")

        with self._lock:
            task_id = uuid4().hex
            task = {
                "task_id": task_id,
                "skill_id": skill_id.strip(),
                "state": "created",
                "plan": None,
                "approval": None,
                "execution_authorized": False,
                "executed_skill_code": False,
                "installed_anything": False,
                "created_at": _now(),
                "updated_at": _now(),
                "events": [],
            }

            self._event(
                task,
                "task_created",
                {"skill_id": skill_id.strip()},
            )

            self._persist_task(task)
            self._tasks[task_id] = task
            return deepcopy(task)

    def transition(self, task_id, new_state, details=None):
        if new_state not in STATES:
            raise ValueError("Unknown execution state.")

        with self._lock:
            task = self._get_task(task_id)
            current = task["state"]

            if new_state in {
                "review_required", "awaiting_approval",
                "approved", "blocked", "ready",
            }:
                raise ValueError(
                    "This state requires its dedicated controller method."
                )

            cancellation_allowed = (
                new_state == "cancelled"
                and current not in TERMINAL_STATES
            )

            if (
                not cancellation_allowed
                and new_state not in TRANSITIONS[current]
            ):
                raise ValueError(
                    f"Transition not allowed: {current} -> {new_state}"
                )

            if new_state == "completed":
                execution = task.get("execution_result")
                verification = task.get("verification_result")

                manifest = (
                    task.get("plan", {}).get("execution_preparation", {}).get("execution_manifest")
                    if isinstance(task.get("plan"), dict) else None
                )
                stages = task.get("stage_progress")
                all_stages_verified = (
                    isinstance(stages, list) and bool(stages)
                    and all(
                        isinstance(stage, dict)
                        and stage.get("status") == "verified"
                        and isinstance(stage.get("result"), dict)
                        and stage["result"].get("ok") is True
                        and isinstance(stage.get("verification"), dict)
                        and stage["verification"].get("passed") is True
                        for stage in stages
                    )
                )
                command_execution_ok = (
                    isinstance(execution, dict)
                    and execution.get("ok") is True
                    and execution.get("commands_executed") is True
                    and isinstance(execution.get("commands_total"), int)
                    and not isinstance(execution.get("commands_total"), bool)
                    and execution["commands_total"] > 0
                    and isinstance(execution.get("commands_run"), int)
                    and not isinstance(execution.get("commands_run"), bool)
                    and execution["commands_run"] == execution["commands_total"]
                )
                agent_only_execution_ok = (
                    isinstance(execution, dict)
                    and execution.get("ok") is True
                    and execution.get("commands_executed") is False
                    and execution.get("commands_total") == 0
                    and execution.get("commands_run") == 0
                    and execution.get("agent_stages_completed") == len(stages or [])
                    and manifest == []
                    and all_stages_verified
                )
                execution_ok = command_execution_ok or agent_only_execution_ok

                checks = (
                    verification.get("checks")
                    if isinstance(verification, dict) else None
                )
                verification_ok = (
                    isinstance(verification, dict)
                    and verification.get("ok") is True
                    and isinstance(checks, list)
                    and bool(checks)
                    and all(
                        isinstance(check, dict)
                        and check.get("passed") is True
                        for check in checks
                    )
                )

                if not execution_ok:
                    raise PermissionError(
                        "Task cannot complete without successful execution."
                    )
                if not verification_ok:
                    raise PermissionError(
                        "Task cannot complete without successful verification."
                    )

            if new_state == "running":
                approval = task.get("approval")
                plan = task.get("plan")
                preparation = (
                    plan.get("execution_preparation")
                    if isinstance(plan, dict) else None
                )

                authorized = (
                    current == "approved"
                    and task.get("execution_authorized") is True
                    and isinstance(approval, dict)
                    and approval.get("approved") is True
                    and isinstance(preparation, dict)
                    and preparation.get("execution_ready") is True
                    and (
                        preparation.get("commands_executable") is True
                        or (
                            preparation.get("agent_actions_supported") is True
                            and preparation.get("execution_manifest") == []
                        )
                    )
                )

                if not authorized:
                    raise PermissionError(
                        "Execution requires an approved task and a ready execution engine."
                    )

            task["state"] = new_state
            self._event(task, "state_changed", {
                **(details if isinstance(details, dict) else {}),
                "from": current,
                "to": new_state,
            })

            self._persist_task(task)
            return deepcopy(task)

    def set_plan(self, task_id, plan):
        if not isinstance(plan, dict) or not plan.get("ok"):
            raise ValueError("A valid execution plan is required.")

        with self._lock:
            task = self._get_task(task_id)

            if task["state"] not in {"planning", "review_required"}:
                raise ValueError("The task is not in the planning phase.")

            status = plan.get("status")
            preparation = plan.get("execution_preparation")
            execution_ready = (
                isinstance(preparation, dict)
                and preparation.get("execution_ready") is True
                and (
                    preparation.get("commands_executable") is True
                    or (
                        preparation.get("agent_actions_supported") is True
                        and preparation.get("execution_manifest") == []
                    )
                )
            )

            if status == "not_ready":
                next_state = "blocked"
            elif status == "partially_ready":
                next_state = "review_required"
            elif status == "ready_for_review" and execution_ready:
                next_state = "awaiting_approval"
            elif status == "ready_for_review":
                next_state = "blocked"
                plan["status"] = "not_ready"
                reasons = plan.setdefault("reasons", [])
                if isinstance(reasons, list):
                    reasons.append(
                        "محرك التنفيذ لا يملك منفذًا فعليًا جاهزًا لهذه المهمة."
                    )
            else:
                raise ValueError("Unknown execution plan status.")

            preparation = plan.get("execution_preparation")
            preparation_stages = (
                preparation.get("stages", [])
                if isinstance(preparation, dict) else []
            )

            if not isinstance(preparation_stages, list) or len(preparation_stages) > 100:
                raise ValueError("Invalid execution stages")

            stage_progress = []
            seen_stage_ids = set()

            for index, stage in enumerate(preparation_stages, 1):
                if not isinstance(stage, dict):
                    raise ValueError("Invalid execution stage")

                stage_id = stage.get("stage_id")
                title = stage.get("title") or stage.get("name") or stage_id

                if (
                    not isinstance(stage_id, str)
                    or not stage_id.strip()
                    or len(stage_id) > 100
                    or stage_id in seen_stage_ids
                    or not isinstance(title, str)
                    or not title.strip()
                ):
                    raise ValueError("Invalid or duplicate stage identity")

                seen_stage_ids.add(stage_id)
                stage_progress.append({
                    "stage_id": stage_id,
                    "order": index,
                    "title": title[:300],
                    "status": "queued",
                    "result": None,
                    "verification": None,
                })

            task["plan"] = deepcopy(plan)
            task["stage_progress"] = stage_progress
            previous = task["state"]
            task["state"] = next_state

            self._event(task, "plan_assessed", {
                "from": previous,
                "to": next_state,
                "plan_status": status,
                "execution_authorized": False,
            })

            self._persist_task(task)
            return deepcopy(task)

    def _validate_dependency_plan_for_approval(self, task):
        plan = task.get("plan")
        if not isinstance(plan, dict):
            raise PermissionError("Execution plan is missing")

        mapping = plan.get("stage_dependency_mapping")
        if not isinstance(mapping, dict):
            raise PermissionError("Stage dependency mapping is missing")

        if mapping.get("human_review_required") is not True:
            raise PermissionError("Human dependency review is not declared")

        if mapping.get("execution_authorized") is not False:
            raise PermissionError("Dependency map contains invalid authorization")

        cycles = mapping.get("cycles")
        if not isinstance(cycles, list) or cycles:
            raise PermissionError("Invalid or cyclic stage dependencies")

        mapped = mapping.get("stages")
        progress = task.get("stage_progress")
        preparation = plan.get("execution_preparation")
        prepared = preparation.get("stages") if isinstance(preparation, dict) else None

        if not isinstance(mapped, list) or not mapped:
            raise PermissionError("Dependency stage map is empty")
        if not isinstance(progress, list) or not progress:
            raise PermissionError("Stage progress is missing")
        if not isinstance(prepared, list) or not prepared:
            raise PermissionError("Prepared execution stages are missing")

        def unique_ids(items, label):
            ids = []
            for item in items:
                if not isinstance(item, dict):
                    raise PermissionError(f"Invalid {label} entry")
                stage_id = item.get("stage_id")
                if not isinstance(stage_id, str) or not stage_id.strip():
                    raise PermissionError(f"Invalid {label} stage ID")
                ids.append(stage_id)
            if len(ids) != len(set(ids)):
                raise PermissionError(f"Duplicate {label} stage IDs")
            return set(ids)

        mapped_ids = unique_ids(mapped, "dependency map")
        progress_ids = unique_ids(progress, "stage progress")
        prepared_ids = unique_ids(prepared, "execution preparation")

        if not (mapped_ids == progress_ids == prepared_ids):
            raise PermissionError("Stage identities do not match across the plan")

        graph = {}
        for item in mapped:
            stage_id = item["stage_id"]
            dependencies = item.get("depends_on")
            if not isinstance(dependencies, list):
                raise PermissionError("Invalid stage dependency list")
            if any(not isinstance(dep, str) for dep in dependencies):
                raise PermissionError("Invalid dependency identifier")
            if len(dependencies) != len(set(dependencies)):
                raise PermissionError("Duplicate stage dependencies")
            if stage_id in dependencies:
                raise PermissionError("A stage cannot depend on itself")
            if any(dep not in mapped_ids for dep in dependencies):
                raise PermissionError("Unknown stage dependency")
            graph[stage_id] = dependencies

        visiting = set()
        visited = set()

        def visit(stage_id):
            if stage_id in visiting:
                raise PermissionError("Stage dependency cycle detected")
            if stage_id in visited:
                return
            visiting.add(stage_id)
            for dependency in graph[stage_id]:
                visit(dependency)
            visiting.remove(stage_id)
            visited.add(stage_id)

        for stage_id in graph:
            visit(stage_id)

    def approve_task(self, task_id, approved):
        if approved is not True:
            raise ValueError("Explicit approval must be True.")

        with self._lock:
            task = self._get_task(task_id)

            if task["state"] != "awaiting_approval":
                raise ValueError(
                    "This task is not awaiting approval."
                )

            if not isinstance(task.get("plan"), dict):
                raise PermissionError("A valid execution plan is required.")

            if task["plan"].get("status") != "ready_for_review":
                raise PermissionError(
                    "The execution plan is not eligible for approval."
                )

            preparation = task["plan"].get("execution_preparation")
            if not (
                isinstance(preparation, dict)
                and preparation.get("execution_ready") is True
                and (
                    preparation.get("commands_executable") is True
                    or (
                        preparation.get("agent_actions_supported") is True
                        and preparation.get("execution_manifest") == []
                    )
                )
            ):
                raise PermissionError(
                    "The execution engine is not ready to execute this task."
                )

            self._validate_dependency_plan_for_approval(task)

            task["approval"] = {
                "approved": True,
                "timestamp": _now(),
            }
            task["execution_authorized"] = True
            task["state"] = "approved"

            self._event(task, "user_approved", {
                "execution_authorized": True,
                "code_executed": False,
            })

            self._persist_task(task)
            return deepcopy(task)

    def _get_stage_progress_entry(self, task, stage_id):
        if not isinstance(stage_id, str) or not stage_id.strip():
            raise ValueError("A valid stage_id is required")

        progress = task.get("stage_progress")
        if not isinstance(progress, list):
            raise ValueError("Stage progress is missing")

        matches = [
            item for item in progress
            if isinstance(item, dict) and item.get("stage_id") == stage_id
        ]
        if len(matches) != 1:
            raise ValueError("Stage not found or identity is ambiguous")
        return matches[0]


    def invalidate_stage_and_dependents(self, task_id, stage_id, reason):
        """Reopen a verified or verification-failed stage and its dependents after revision."""
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
            raise ValueError("A revision reason is required")
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "running" or task.get("execution_authorized") is not True:
                raise PermissionError("An approved running task is required for revision")
            target = self._get_stage_progress_entry(task, stage_id)
            if target.get("status") not in {"verified", "verification_failed"}:
                raise PermissionError(
                    "Only a verified or verification-failed agent stage can be revised"
                )
            plan = task.get("plan")
            mapping = plan.get("stage_dependency_mapping") if isinstance(plan, dict) else None
            mapped_stages = mapping.get("stages") if isinstance(mapping, dict) else None
            if not isinstance(mapped_stages, list):
                raise ValueError("Stage dependency mapping is missing")
            cycles = mapping.get("cycles")
            if not isinstance(cycles, list) or cycles:
                raise ValueError("Stage dependency graph is invalid or cyclic")
            dependencies = {}
            for item in mapped_stages:
                if not isinstance(item, dict):
                    raise ValueError("Invalid stage dependency entry")
                current_id = item.get("stage_id")
                required = item.get("depends_on")
                if (
                    not isinstance(current_id, str) or not current_id
                    or current_id in dependencies
                    or not isinstance(required, list)
                    or any(not isinstance(value, str) or not value for value in required)
                    or len(required) != len(set(required))
                ):
                    raise ValueError("Invalid or duplicate stage dependency definition")
                dependencies[current_id] = required
            progress = task.get("stage_progress")
            progress_ids = {
                item.get("stage_id") for item in progress if isinstance(item, dict)
            } if isinstance(progress, list) else set()
            if not isinstance(progress, list) or set(dependencies) != progress_ids:
                raise ValueError("Stage dependency mapping does not match task progress")
            if any(
                dependency not in progress_ids
                for required in dependencies.values()
                for dependency in required
            ):
                raise ValueError("Stage dependency references an unknown stage")
            invalidated = {stage_id}
            changed = True
            while changed:
                changed = False
                for current_id, required in dependencies.items():
                    if current_id not in invalidated and any(
                        dependency in invalidated for dependency in required
                    ):
                        invalidated.add(current_id)
                        changed = True
            affected = [
                item for item in progress
                if isinstance(item, dict) and item.get("stage_id") in invalidated
            ]
            if any(item.get("status") == "running" for item in affected):
                raise PermissionError("A running stage cannot be invalidated")
            execution_progress = task.get("execution_progress", [])
            if not isinstance(execution_progress, list):
                raise ValueError("Execution progress is invalid")
            task["execution_progress"] = [
                item for item in execution_progress
                if not isinstance(item, dict) or item.get("stage_id") not in invalidated
            ]
            for item in affected:
                item["status"] = "queued"
                item["result"] = None
                item["verification"] = None
                for key in ("started_at", "interrupted_at", "unknown_reason"):
                    item.pop(key, None)
            task["execution_result"] = None
            task["verification_result"] = None
            ordered = [
                item.get("stage_id") for item in progress
                if isinstance(item, dict) and item.get("stage_id") in invalidated
            ]
            self._event(task, "stage_revision_requested", {
                "stage_id": stage_id,
                "invalidated_stages": ordered,
                "reason": reason.strip(),
            })
            self._persist_task(task)
            return {"ok": True, "invalidated_stages": ordered}

    def _validate_stage_dependencies(self, task, stage_id):
        plan = task.get("plan")
        if not isinstance(plan, dict):
            raise ValueError("Execution plan is missing")

        mapping = plan.get("stage_dependency_mapping")
        if not isinstance(mapping, dict):
            raise ValueError("Stage dependency mapping is missing")

        cycles = mapping.get("cycles")
        if not isinstance(cycles, list):
            raise ValueError("Invalid dependency cycle data")
        if cycles:
            raise ValueError("Stage execution blocked: dependency cycle detected")

        mapped_stages = mapping.get("stages")
        if not isinstance(mapped_stages, list):
            raise ValueError("Invalid dependency stage mapping")

        matches = [
            item for item in mapped_stages
            if isinstance(item, dict) and item.get("stage_id") == stage_id
        ]
        if len(matches) != 1:
            raise ValueError("Stage dependency definition is missing or ambiguous")

        dependencies = matches[0].get("depends_on")
        if not isinstance(dependencies, list):
            raise ValueError("Invalid stage dependency list")

        progress = task.get("stage_progress")
        if not isinstance(progress, list):
            raise ValueError("Stage progress is missing")

        known_ids = {
            item.get("stage_id")
            for item in progress
            if isinstance(item, dict)
        }

        if len(dependencies) != len(set(dependencies)):
            raise ValueError("Duplicate stage dependencies")

        for dependency_id in dependencies:
            if not isinstance(dependency_id, str) or dependency_id not in known_ids:
                raise ValueError("Unknown stage dependency")

            dependency = self._get_stage_progress_entry(task, dependency_id)
            if dependency.get("status") != "verified":
                raise PermissionError(
                    f"Stage blocked: prerequisite {dependency_id} is not verified"
                )

    def record_stage_started(self, task_id, stage_id):
        # Use the database row as the source of truth. The in-process RLock
        # cannot coordinate two server/controller instances sharing SQLite.
        # BEGIN IMMEDIATE serializes competing stage-start claims across them.
        with self._lock:
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT payload FROM execution_tasks WHERE task_id = ?",
                    (str(task_id),),
                ).fetchone()
                if row is None:
                    raise KeyError("Execution task not found.")
                task = json.loads(row["payload"])
                if not isinstance(task, dict) or task.get("task_id") != str(task_id):
                    raise ValueError("Persisted execution task is invalid")
                stage = self._get_stage_progress_entry(task, stage_id)
                if stage.get("status") != "queued":
                    raise ValueError("Only a queued stage can start")
                if task.get("state") != "running":
                    raise ValueError("Task is not running")
                self._validate_stage_dependencies(task, stage_id)

                stage["status"] = "running"
                stage["started_at"] = _now()
                self._event(task, "stage_started", {
                    "stage_id": stage_id,
                    "order": stage.get("order"),
                })
                payload = json.dumps(
                    task, ensure_ascii=False, separators=(",", ":")
                )
                db.execute(
                    "UPDATE execution_tasks SET payload = ?, updated_at = ? WHERE task_id = ?",
                    (payload, task["updated_at"], str(task_id)),
                )
            self._tasks[str(task_id)] = task
            self._persisted_payloads[str(task_id)] = payload
            return deepcopy(stage)

    def record_stage_result(self, task_id, stage_id, result):
        if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
            raise ValueError("Stage result requires a boolean ok field")

        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "running":
                raise ValueError("Task is not running")

            stage = self._get_stage_progress_entry(task, stage_id)
            if stage.get("status") != "running":
                raise ValueError("Stage is not running")

            stage["status"] = "completed" if result["ok"] else "failed"
            stage["result"] = {
                "ok": result["ok"],
                "summary": str(result.get("summary", ""))[:4000],
                "completed_at": _now(),
            }

            artifacts = result.get("artifacts")
            if isinstance(artifacts, list):
                stage["result"]["artifacts"] = [
                    str(item)[:1000]
                    for item in artifacts[:50]
                    if isinstance(item, (str, int))
                ]

            self._event(task, "stage_result_recorded", {
                "stage_id": stage_id,
                "success": result["ok"],
            })
            self._persist_task(task)
            return deepcopy(stage)

    def record_stage_verification(self, task_id, stage_id, report):
        if not isinstance(report, dict) or not isinstance(report.get("passed"), bool):
            raise ValueError("Verification requires a boolean passed field")

        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") not in {"running", "verifying"}:
                raise ValueError("Task is not in an active execution phase")

            stage = self._get_stage_progress_entry(task, stage_id)
            if stage.get("status") != "completed":
                raise ValueError("Only a completed stage can be verified")
            if stage.get("verification") is not None:
                raise ValueError("Stage verification was already recorded")

            stage["verification"] = {
                "passed": report["passed"],
                "summary": str(report.get("summary", ""))[:4000],
                "verified_at": _now(),
            }
            stage["status"] = (
                "verified" if report["passed"] else "verification_failed"
            )

            self._event(task, "stage_verification_recorded", {
                "stage_id": stage_id,
                "passed": report["passed"],
            })
            self._persist_task(task)
            return deepcopy(stage)

    def record_command_started(self, task_id, item):
        if not isinstance(item, dict):
            raise ValueError("Invalid execution manifest item")
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "running":
                raise ValueError("Task is not running")

            plan = task.get("plan")
            preparation = plan.get("execution_preparation") if isinstance(plan, dict) else None
            manifest = preparation.get("execution_manifest") if isinstance(preparation, dict) else None
            if not isinstance(manifest, list) or not manifest:
                raise ValueError("Approved execution manifest is missing")

            order = item.get("order")
            if not isinstance(order, int) or isinstance(order, bool) or not 1 <= order <= len(manifest):
                raise ValueError("Command order is outside the approved manifest")
            approved_item = manifest[order - 1]
            if not isinstance(approved_item, dict) or approved_item.get("order") != order:
                raise ValueError("Approved manifest order is invalid")

            for key in ("command", "stage_id", "argv", "cwd", "timeout", "stdout_path"):
                if key in approved_item and item.get(key) != approved_item.get(key):
                    raise PermissionError("Command differs from the approved manifest")
            if item.get("command") != approved_item.get("command"):
                raise PermissionError("Command differs from the approved manifest")

            stage = self._get_stage_progress_entry(task, approved_item.get("stage_id"))
            if stage.get("status") != "running":
                raise ValueError("The command's stage has not been started")

            progress = task.setdefault("execution_progress", [])
            if not isinstance(progress, list):
                raise ValueError("Invalid execution progress")
            if any(isinstance(x, dict) and x.get("order") == order for x in progress):
                raise ValueError("Command order already recorded")
            entry = {
                "order": order,
                "stage_id": approved_item.get("stage_id"),
                "command": str(approved_item.get("command", ""))[:2000],
                "source": approved_item.get("source"),
                "line": approved_item.get("line"),
                "stdout_path": approved_item.get("stdout_path"),
                "status": "running",
                "started_at": _now(),
            }
            progress.append(entry)
            self._event(task, "command_execution_started", {
                "order": order, "command": entry["command"],
                "stage_id": entry["stage_id"],
            })
            self._persist_task(task)
            return deepcopy(entry)

    def record_command_result(self, task_id, order, result):
        if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
            raise ValueError("Command result requires a boolean ok field")
        returncode = result.get("returncode")
        if returncode is not None and (
            not isinstance(returncode, int) or isinstance(returncode, bool)
        ):
            raise ValueError("Command return code must be an integer or null")
        for field in ("stdout", "stderr", "error"):
            if field in result and not isinstance(result[field], str):
                raise ValueError(f"Command {field} must be text")
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "running":
                raise ValueError("Task is not running")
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
                "status": "completed" if result["ok"] else "failed",
                "ok": result["ok"],
                "returncode": returncode,
                "stdout": result.get("stdout", "")[:12000],
                "stderr": result.get("stderr", "")[:12000],
                "error": result.get("error", "")[:2000],
                "completed_at": _now(),
            })
            self._event(task, "command_execution_recorded", {
                "order": order, "success": result["ok"],
            })
            self._persist_task(task)
            return deepcopy(entry)

    def mark_running_commands_unknown(self, task_id, reason=""):
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") not in {"running", "verifying"}:
                return 0

            progress = task.get("execution_progress", [])
            if not isinstance(progress, list):
                return 0

            now = _now()
            orders = []
            for entry in progress:
                if isinstance(entry, dict) and entry.get("status") == "running":
                    entry["status"] = "unknown"
                    entry["interrupted_at"] = now
                    entry["unknown_reason"] = str(reason)[:1000]
                    orders.append(entry.get("order"))

            if orders:
                self._event(task, "command_result_unknown_after_exception", {
                    "orders": orders,
                    "reason": str(reason)[:1000],
                })
                self._persist_task(task)

            return len(orders)

    def record_execution_result(self, task_id, result):
        if not isinstance(result, dict):
            raise ValueError("Invalid execution result")
        for field in ("ok", "commands_executed"):
            if not isinstance(result.get(field), bool):
                raise ValueError(f"Execution result requires boolean {field}")
        total = result.get("commands_total")
        ran = result.get("commands_run")
        executed = result.get("commands_executed")
        if (
            not isinstance(total, int) or isinstance(total, bool) or total < 0
            or not isinstance(ran, int) or isinstance(ran, bool)
            or ran < 0 or ran > total
            or not isinstance(executed, bool)
        ):
            raise ValueError("Execution command totals are invalid")
        results = result.get("results")
        if not isinstance(results, list) or len(results) != total:
            raise ValueError("Execution result details do not match command totals")
        if result.get("ok") is not True or ran != total:
            raise PermissionError("Only a fully successful execution can be finalized")
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "verifying" or task.get("execution_authorized") is not True:
                raise PermissionError("An authorized task in verification is required")
            plan = task.get("plan")
            preparation = plan.get("execution_preparation") if isinstance(plan, dict) else None
            manifest = preparation.get("execution_manifest") if isinstance(preparation, dict) else None
            progress = task.get("execution_progress")
            if not isinstance(manifest, list) or len(manifest) != total:
                raise ValueError("Execution totals differ from the approved manifest")
            if total == 0:
                stage_progress = task.get("stage_progress")
                if (
                    executed is not False or manifest != [] or progress not in (None, [])
                    or not isinstance(stage_progress, list) or not stage_progress
                    or result.get("agent_stages_completed") != len(stage_progress)
                    or any(
                        not isinstance(stage, dict)
                        or stage.get("status") != "verified"
                        or not isinstance(stage.get("result"), dict)
                        or stage["result"].get("ok") is not True
                        or not isinstance(stage.get("verification"), dict)
                        or stage["verification"].get("passed") is not True
                        for stage in stage_progress
                    )
                ):
                    raise PermissionError(
                        "A zero-command task requires every agent stage to be verified."
                    )
                task["execution_result"] = deepcopy(result)
                task["executed_skill_code"] = False
                self._event(task, "execution_result_recorded", {
                    "commands_executed": False, "success": True,
                    "agent_stages_completed": len(stage_progress),
                })
                self._persist_task(task)
                return deepcopy(task)
            if executed is not True:
                raise PermissionError("A command manifest requires successful command execution")
            if not isinstance(progress, list) or len(progress) != total:
                raise ValueError("Recorded command progress is incomplete")
            recorded = {item.get("order"): item for item in progress if isinstance(item, dict)}
            if len(recorded) != total:
                raise ValueError("Recorded command orders are invalid")
            for index, approved in enumerate(manifest, 1):
                item = recorded.get(index)
                if (
                    not isinstance(approved, dict) or not isinstance(item, dict)
                    or item.get("status") != "completed" or item.get("ok") is not True
                    or item.get("command") != approved.get("command")
                    or item.get("stage_id") != approved.get("stage_id")
                    or item.get("stdout_path") != approved.get("stdout_path")
                ):
                    raise PermissionError("Recorded commands do not match successful approved execution")
            task["execution_result"] = deepcopy(result)
            task["executed_skill_code"] = True
            self._event(task, "execution_result_recorded", {
                "commands_executed": True, "success": True,
            })
            self._persist_task(task)
            return deepcopy(task)

    def record_verification_result(self, task_id, report):
        if not isinstance(report, dict):
            raise ValueError("Invalid verification report")

        checks = report.get("checks")
        if not isinstance(checks, list) or not checks or len(checks) > 100:
            raise ValueError("Verification checks must be a non-empty list")

        normalized = []
        for check in checks:
            if not isinstance(check, dict):
                raise ValueError("Invalid verification check")

            check_id = check.get("id", check.get("name"))
            passed = check.get("passed")

            if not isinstance(check_id, str) or not check_id.strip():
                raise ValueError("Verification check requires an id or name")
            if not isinstance(passed, bool):
                raise ValueError("Verification check requires a boolean result")

            item = {
                "id": check_id.strip()[:200],
                "passed": passed,
            }
            if isinstance(check.get("evidence"), str):
                item["evidence"] = check["evidence"][:4000]
            normalized.append(item)

        result = {
            "ok": all(item["passed"] for item in normalized),
            "checks": normalized,
        }

        artifacts = report.get("artifacts", [])
        if not isinstance(artifacts, list) or len(artifacts) > 200:
            raise ValueError("Verification artifacts must be a bounded list")
        normalized_artifacts = []
        for artifact in artifacts:
            if (
                not isinstance(artifact, str)
                or not artifact.strip()
                or len(artifact) > 1000
                or "\\" in artifact
                or "\x00" in artifact
            ):
                raise ValueError("Invalid verified artifact path")
            from pathlib import PurePosixPath
            artifact_path = PurePosixPath(artifact)
            if (
                artifact_path.is_absolute()
                or not artifact_path.parts
                or any(part in ("", ".", "..") or part.startswith(".")
                       for part in artifact_path.parts)
                or artifact_path.parts[0] == "inputs"
            ):
                raise ValueError("Verified artifact path is outside the output workspace")
            if artifact not in normalized_artifacts:
                normalized_artifacts.append(artifact)
        if normalized_artifacts and not result["ok"]:
            raise ValueError("Failed verification cannot publish artifacts")
        if normalized_artifacts:
            result["artifacts"] = normalized_artifacts

        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "verifying":
                raise ValueError("Task is not in the verification phase")

            # Final verification is not allowed to bypass the per-stage
            # verification loop. Every documented stage must have a successful
            # execution result and an explicit passing verification record.
            stage_progress = task.get("stage_progress")
            if not isinstance(stage_progress, list) or not stage_progress:
                raise PermissionError(
                    "Final verification requires recorded stage progress."
                )
            for stage in stage_progress:
                if not isinstance(stage, dict):
                    raise PermissionError("Stage progress contains an invalid entry.")
                if stage.get("status") != "verified":
                    raise PermissionError(
                        "Final verification requires every stage to be verified."
                    )
                stage_result = stage.get("result")
                stage_verification = stage.get("verification")
                if not (
                    isinstance(stage_result, dict)
                    and stage_result.get("ok") is True
                    and isinstance(stage_verification, dict)
                    and stage_verification.get("passed") is True
                ):
                    raise PermissionError(
                        "A stage is missing successful execution or verification evidence."
                    )

            task["verification_result"] = deepcopy(result)
            self._event(task, "verification_result_recorded", {
                "success": result["ok"],
                "checks_total": len(normalized),
                "checks_passed": sum(
                    1 for item in normalized if item["passed"]
                ),
            })
            self._persist_task(task)
            return deepcopy(task)

    def prepare_task_recovery(self, task_id):
        """Prepare a safely interrupted task for fresh user approval.

        Recovery is deliberately conservative: only queued and already verified
        stages are resumable. Unknown/running/partially completed stages or
        commands require manual inspection and are never replayed automatically.
        """
        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "failed":
                raise ValueError("Only an interrupted failed task can be recovered")

            events = task.get("events", [])
            interrupted = any(
                isinstance(event, dict)
                and event.get("event") == "interrupted_after_restart"
                for event in events
            )
            if not interrupted:
                raise PermissionError("Task did not fail because of a server restart")

            plan = task.get("plan")
            preparation = (
                plan.get("execution_preparation")
                if isinstance(plan, dict) else None
            )
            if not (
                isinstance(plan, dict)
                and plan.get("status") == "ready_for_review"
                and isinstance(preparation, dict)
                and preparation.get("execution_ready") is True
                and (
                    preparation.get("commands_executable") is True
                    or (
                        preparation.get("agent_actions_supported") is True
                        and preparation.get("execution_manifest") == []
                    )
                )
            ):
                raise PermissionError("The original approved plan is not recoverable")

            # Re-check the dependency graph and exact stage identities before
            # changing the persisted task state.
            self._validate_dependency_plan_for_approval(task)
            prepared_stages = preparation.get("stages")
            manifest = preparation.get("execution_manifest")
            stages = task.get("stage_progress")
            commands = task.get("execution_progress", [])
            if (
                not isinstance(prepared_stages, list)
                or not isinstance(manifest, list)
                or len(manifest) > 500
                or (
                    not manifest
                    and preparation.get("agent_actions_supported") is not True
                )
                or (
                    manifest
                    and preparation.get("commands_executable") is not True
                )
                or not isinstance(stages, list)
                or not stages
                or not isinstance(commands, list)
                or len(commands) > len(manifest)
            ):
                raise PermissionError("Recovery progress or execution manifest is invalid")

            stage_status = {}
            for index, item in enumerate(stages, 1):
                if (
                    not isinstance(item, dict)
                    or item.get("status") not in {"queued", "verified"}
                    or item.get("order") != index
                ):
                    raise PermissionError("Recovery requires manual review of uncertain stage results")
                stage_id = item.get("stage_id")
                if not isinstance(stage_id, str) or stage_id in stage_status:
                    raise PermissionError("Recovery stage identities are invalid")
                stage_status[stage_id] = item.get("status")

            dependency_map = plan.get("stage_dependency_mapping", {}).get("stages", [])
            for dependency_entry in dependency_map:
                stage_id = dependency_entry.get("stage_id")
                if stage_status.get(stage_id) == "verified":
                    dependencies = dependency_entry.get("depends_on", [])
                    if any(stage_status.get(dep) != "verified" for dep in dependencies):
                        raise PermissionError(
                            "A verified stage has an unverified dependency; recovery requires manual review"
                        )

            expected_commands = {}
            for index, item in enumerate(manifest, 1):
                if (
                    not isinstance(item, dict)
                    or item.get("order") != index
                    or not isinstance(item.get("stage_id"), str)
                    or item.get("stage_id") not in stage_status
                    or not isinstance(item.get("command"), str)
                    or not item.get("command").strip()
                ):
                    raise PermissionError("Recovery execution manifest is invalid")
                expected_commands[index] = item

            seen_orders = set()
            for item in commands:
                if not isinstance(item, dict):
                    raise PermissionError("Recovery command history is invalid")
                order = item.get("order")
                if (
                    not isinstance(order, int)
                    or isinstance(order, bool)
                    or order not in expected_commands
                    or order in seen_orders
                ):
                    raise PermissionError("Recovery command history has invalid or duplicate orders")
                expected = expected_commands[order]
                if (
                    item.get("status") != "completed"
                    or item.get("ok") is not True
                    or item.get("stage_id") != expected.get("stage_id")
                    or item.get("command") != expected.get("command")
                    or item.get("stdout_path") != expected.get("stdout_path")
                    or item.get("returncode") not in (None, 0)
                    or stage_status.get(expected.get("stage_id")) != "verified"
                ):
                    raise PermissionError(
                        "Recovery requires manual review of uncertain command results or manifest mismatches"
                    )
                seen_orders.add(order)

            # A verified stage must have a successful record for every command
            # in its approved manifest. A queued stage must have none.
            for order, expected in expected_commands.items():
                stage_state = stage_status[expected["stage_id"]]
                if stage_state == "verified" and order not in seen_orders:
                    raise PermissionError("Verified stage is missing a completed manifest command")
                if stage_state == "queued" and order in seen_orders:
                    raise PermissionError("Queued stage contains a previously executed command")

            verified_stage_ids = {
                stage_id for stage_id, status in stage_status.items()
                if status == "verified"
            }
            previous = task["state"]
            task["state"] = "awaiting_approval"
            task["approval"] = None
            task["execution_authorized"] = False
            task.pop("execution_result", None)
            task.pop("verification_result", None)
            self._event(task, "task_recovery_prepared", {
                "from": previous,
                "to": "awaiting_approval",
                "verified_stages_preserved": sorted(verified_stage_ids),
                "queued_stages": [
                    stage_id for stage_id, status in stage_status.items()
                    if status == "queued"
                ],
                "fresh_user_approval_required": True,
                "unknown_work_replayed": False,
            })
            self._persist_task(task)
            return deepcopy(task)

    def get_task(self, task_id):
        with self._lock:
            return deepcopy(self._get_task(task_id))

    def list_tasks(self):
        with self._lock:
            return deepcopy(list(self._tasks.values()))


controller = ExecutionController(recover_interrupted=True)
