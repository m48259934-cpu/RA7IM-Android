from pathlib import Path
import shutil
import py_compile

path = Path("engine/runtime/execution_controller.py")
source = path.read_text(encoding="utf-8")
lines = source.splitlines(keepends=True)

if "def record_verification_result(" in source:
    raise SystemExit("PATCH_ALREADY_PRESENT")

def locate(lines, text):
    found = [
        i for i, line in enumerate(lines)
        if line.strip() == text
    ]
    if len(found) != 1:
        raise SystemExit(
            f"ANCHOR_ERROR: {text} (matches={len(found)})"
        )
    return found[0]

transition_index = locate(
    lines, 'if new_state == "running":'
)
indent = lines[transition_index][
    :len(lines[transition_index]) -
    len(lines[transition_index].lstrip())
]

gate = '''if new_state == "completed":
    execution = task.get("execution_result")
    verification = task.get("verification_result")

    execution_ok = (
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

'''.splitlines(keepends=True)

gate = [
    indent + line if line.strip() else line
    for line in gate
]
lines[transition_index:transition_index] = gate
source = "".join(lines)

lines = source.splitlines(keepends=True)
method_index = locate(lines, "def get_task(self, task_id):")

method = '''    def record_verification_result(self, task_id, report):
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

        with self._lock:
            task = self._get_task(task_id)
            if task.get("state") != "verifying":
                raise ValueError("Task is not in the verification phase")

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

'''

lines.insert(method_index, method)
updated = "".join(lines)

backup = path.with_name(
    path.name + ".bak-verification-gate-v3"
)
if backup.exists():
    raise SystemExit("BACKUP_ALREADY_EXISTS")

shutil.copy2(path, backup)
path.write_text(updated, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("PATCH_APPLIED")
print("BACKUP:", backup)
print("SYNTAX_CHECK_PASSED")
