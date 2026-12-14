from pathlib import Path
import shutil
import re

reg = Path("tool/registry.py")
srv = Path("assistant/server.py")
r = reg.read_text(encoding="utf-8")
s = srv.read_text(encoding="utf-8")

if "list_engine_files" in r or "approve_engine_change" in s:
    raise SystemExit("توجد آثار ربط سابق؛ أوقف التعديل للمراجعة")

schemas = '''
    {
        "type": "function",
        "function": {
            "name": "list_engine_files",
            "description": "استعراض ملفات المحرك المسموح بها داخل assistant وengine وtool وtests.",
            "parameters": {"type": "object", "properties": {
                "directory": {"type": ["string", "null"]},
                "limit": {"type": ["integer", "null"]}
            }, "required": [], "additionalProperties": False}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_engine_file",
            "description": "قراءة ملف مصدر من مجلدات المحرك المسموح بها.",
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"}
            }, "required": ["path"], "additionalProperties": False}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_engine_files",
            "description": "البحث النصي داخل ملفات المحرك المسموح بها.",
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string"},
                "directory": {"type": ["string", "null"]},
                "limit": {"type": ["integer", "null"]}
            }, "required": ["query"], "additionalProperties": False}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "propose_engine_file_change",
            "description": "اقتراح تعديل لملف مصدر. لا يطبق التعديل؛ ينشئ مسودة تنتظر موافقة المستخدم.",
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "reason": {"type": "string"}
            }, "required": ["path", "content", "reason"], "additionalProperties": False}
        }
    },
'''

marker = "\n]\n\n\ndef dispatch_tool"
if r.count(marker) != 1:
    raise SystemExit("موضع سجل الأدوات غير مطابق؛ لم تُعدّل الملفات")
r = r.replace(marker, "\n" + schemas.rstrip() + marker, 1)

imp = "from tool.agent import run_agent"
dev_imp = (
    "from tool.development import list_engine_files, read_engine_file, "
    "search_engine_files, propose_engine_file_change, apply_engine_change"
)
if s.count(imp) != 1:
    raise SystemExit("موضع الاستيراد غير مطابق")
s = s.replace(imp, imp + "\n" + dev_imp, 1)

pattern = r'(?m)^([ \t]*)"read_task_skill_file": self\.agent_read_task_skill_file,$'
addition = (
    '\n\\1"list_engine_files": list_engine_files,'
    '\n\\1"read_engine_file": read_engine_file,'
    '\n\\1"search_engine_files": search_engine_files,'
    '\n\\1"propose_engine_file_change": propose_engine_file_change,'
)
s, count = re.subn(pattern, lambda m: m.group(1) + '"read_task_skill_file": self.agent_read_task_skill_file,' + addition.replace("\\1", m.group(1)), s)
if count != 2:
    raise SystemExit(f"عدد مواضع handlers غير المتوقع: {count}")

method = '''
    def approve_engine_change(self):
        parts = urlsplit(self.path).path.strip("/").split("/")
        if len(parts) != 4 or parts[:2] != ["api", "development"] or parts[3] != "approve":
            return self.send_json(404, {"ok": False, "error": "Development draft not found"})
        try:
            length = self.get_content_length()
            if length is None or length > 16000:
                return self.send_json(400, {"ok": False, "error": "Invalid approval request size"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or payload.get("approved") is not True:
                return self.send_json(400, {"ok": False, "error": "Explicit approval is required"})
            result = apply_engine_change(parts[2])
            return self.send_json(200, result)
        except FileNotFoundError:
            return self.send_json(404, {"ok": False, "error": "Development draft not found"})
        except RuntimeError as exc:
            return self.send_json(409, {"ok": False, "error": str(exc)})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            print("[RA7IM] Development approval error:", repr(exc), flush=True)
            return self.send_json(500, {"ok": False, "error": "Development change failed"})

'''
post_marker = "    def do_POST(self):"
if s.count(post_marker) != 1:
    raise SystemExit("موضع do_POST غير مطابق")
s = s.replace(post_marker, method + post_marker, 1)

post_at = s.index(post_marker)
head, tail = s[:post_at], s[post_at:]
route = '        if route == "/api/tasks":'
if tail.count(route) != 1:
    raise SystemExit("موضع مسار POST غير مطابق")
tail = tail.replace(
    route,
    '        if route.startswith("/api/development/") and route.endswith("/approve"):\n'
    '            return self.approve_engine_change()\n' + route,
    1
)
s = head + tail

shutil.copy2(reg, str(reg) + ".bak-development-tools")
shutil.copy2(srv, str(srv) + ".bak-development-tools")
reg.write_text(r, encoding="utf-8")
srv.write_text(s, encoding="utf-8")
print("PATCH_APPLIED")
