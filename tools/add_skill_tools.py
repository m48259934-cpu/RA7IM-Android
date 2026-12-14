import ast
from pathlib import Path

path = Path("tool/registry.py")
source = path.read_text(encoding="utf-8")

if "list_installed_skills" in source or "assess_skill_for_task" in source:
    raise SystemExit("STOP: one or both tools already exist")

tree = ast.parse(source)
target = None

for node in tree.body:
    if isinstance(node, ast.Assign):
        if any(isinstance(t, ast.Name) and t.id == "TOOL_SCHEMAS" for t in node.targets):
            target = node.value
            break

if not isinstance(target, ast.List):
    raise SystemExit("STOP: TOOL_SCHEMAS is not a list")

lines = source.splitlines(keepends=True)
closing_line = target.end_lineno - 1
if closing_line < 0 or lines[closing_line].strip() != "]":
    raise SystemExit("STOP: could not safely locate schema list closing bracket")

schemas = '''
    {
        "type": "function",
        "function": {
            "name": "list_installed_skills",
            "description": "عرض ملخصات المهارات المثبتة المتاحة للاختيار. لا ينفذ ملفاتها.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "assess_skill_for_task",
            "description": "تقييم مهارة مثبتة وإنشاء خطة مراجعة لمهمة دون تثبيت أو تشغيل كود المهارة.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_id": {"type": "string"},
                    "available_inputs": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 20
                    },
                    "attachments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string", "enum": ["audio"]},
                                "attachment_id": {"type": "string"}
                            },
                            "required": ["type", "attachment_id"],
                            "additionalProperties": False
                        },
                        "maxItems": 10
                    }
                },
                "required": ["skill_id"],
                "additionalProperties": False
            }
        }
    },
'''

candidate = "".join(lines[:closing_line]) + schemas + "".join(lines[closing_line:])

old_def = "def dispatch_tool(name, arguments):"
new_def = "def dispatch_tool(name, arguments, extra_handlers=None):"

old_guard = "if schema is None or name not in FILESYSTEM_TOOLS:"
new_guard = (
    "if schema is None or "
    "(name not in FILESYSTEM_TOOLS and name not in (extra_handlers or {})):"
)

old_return = "    return FILESYSTEM_TOOLS[name](**clean_arguments)"
new_return = '''    if name in FILESYSTEM_TOOLS:
        return FILESYSTEM_TOOLS[name](**clean_arguments)

    handler = (extra_handlers or {}).get(name)
    if not callable(handler):
        raise ValueError("الأداة غير متاحة في هذا السياق")
    return handler(**clean_arguments)'''

for old, new, label in [
    (old_def, new_def, "dispatch definition"),
    (old_guard, new_guard, "allowlist guard"),
    (old_return, new_return, "dispatch return"),
]:
    if candidate.count(old) != 1:
        raise SystemExit("STOP: unexpected occurrence count for " + label)
    candidate = candidate.replace(old, new, 1)

# Validate before writing anything.
ast.parse(candidate)

path.write_text(candidate, encoding="utf-8")
print("REGISTRY PATCH: PASS")
print("Python AST validation: PASS")
