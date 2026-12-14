from pathlib import Path
import shutil
import py_compile

controller = Path("engine/runtime/execution_controller.py")
server = Path("assistant/server.py")

c = controller.read_text(encoding="utf-8")
s = server.read_text(encoding="utf-8")

marker = "    def record_execution_result(self, task_id, result):"

method = '''    def mark_running_commands_unknown(self, task_id, reason=""):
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

'''

if "def mark_running_commands_unknown(" not in c:
    if c.count(marker) != 1:
        raise SystemExit("تعذر تحديد موضع دالة المحرك")
    c = c.replace(marker, method + marker, 1)

if "controller.mark_running_commands_unknown(task_id, str(exc))" not in s:
    lines = s.splitlines(keepends=True)
    found = False

    for i, line in enumerate(lines):
        if 'if task.get("state") in {"running", "verifying"}:' in line:
            for j in range(i + 1, min(i + 4, len(lines))):
                if "controller.transition(task_id, \"failed\"" in lines[j]:
                    indent = lines[j][:len(lines[j]) - len(lines[j].lstrip())]
                    lines.insert(j, indent + 'controller.mark_running_commands_unknown(task_id, str(exc))\n')
                    found = True
                    break
            if found:
                break

    if not found:
        raise SystemExit("لم أجد موضع الانتقال إلى failed داخل كتلة الاستثناء")
    s = "".join(lines)

cbak = Path(str(controller) + ".bak-unknown-command-exception")
sbak = Path(str(server) + ".bak-unknown-command-exception")

if not cbak.exists():
    shutil.copy2(controller, cbak)
if not sbak.exists():
    shutil.copy2(server, sbak)

controller.write_text(c, encoding="utf-8")
server.write_text(s, encoding="utf-8")

try:
    py_compile.compile(str(controller), doraise=True)
    py_compile.compile(str(server), doraise=True)
except Exception:
    shutil.copy2(cbak, controller)
    shutil.copy2(sbak, server)
    raise

print("PATCH_APPLIED")
print("BACKUPS_CREATED")
print("SYNTAX_CHECK_PASSED")
