from pathlib import Path
from datetime import datetime
import ast
import re
import shutil
import py_compile

path = Path("assistant/server.py")
source = path.read_text(encoding="utf-8")

if "def agent_assess_skill_for_task(" in source:
    raise SystemExit("STOP: Agent handlers already exist.")

# Add handlers before the existing task endpoint.
anchor = "    def create_execution_task(self):"
if source.count(anchor) != 1:
    raise SystemExit("STOP: Task method anchor is ambiguous.")

handlers = '''    def agent_list_installed_skills(self):
        return {"skills": self.list_skills()}

    def agent_assess_skill_for_task(
        self, skill_id, available_inputs=None, attachments=None
    ):
        if not isinstance(skill_id, str) or not skill_id.strip():
            raise ValueError("skill_id is required")

        if available_inputs is None:
            available_inputs = []
        if (
            not isinstance(available_inputs, list)
            or len(available_inputs) > 20
            or any(not isinstance(item, str) or len(item) > 300
                   for item in available_inputs)
        ):
            raise ValueError("Invalid available_inputs")

        if attachments is None:
            attachments = []
        if not isinstance(attachments, list) or len(attachments) > 10:
            raise ValueError("Invalid attachments")

        for item in attachments:
            if (
                not isinstance(item, dict)
                or set(item) != {"type", "attachment_id"}
                or item.get("type") != "audio"
                or not isinstance(item.get("attachment_id"), str)
            ):
                raise ValueError("Invalid audio attachment")

        payload = {
            "skill_id": skill_id.strip(),
            "available_inputs": available_inputs,
            "attachments": attachments,
        }
        request = Request(
            f"http://{HOST}:{PORT}/api/tasks",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                message = json.loads(detail).get(
                    "error", "Task assessment failed"
                )
            except (ValueError, AttributeError):
                message = "Task assessment failed"
            raise ValueError(str(message)[:500]) from exc

        if not isinstance(result, dict) or not result.get("ok"):
            raise ValueError("Invalid task assessment result")

        task = result.get("task") or {}
        plan = result.get("plan") or {}
        if not isinstance(task, dict) or not isinstance(plan, dict):
            raise ValueError("Invalid task assessment data")

        skill_id = skill_id.strip()
        skill = next(
            (item for item in self.list_skills()
             if item.get("id") == skill_id),
            {},
        )
        status = plan.get("status", "unknown")
        state = task.get("state", "unknown")

        reasons = plan.get("reasons", [])
        if not isinstance(reasons, list):
            reasons = [str(reasons)]

        summary = {
            "ready_for_review": "الخطة جاهزة للمراجعة والموافقة.",
            "partially_ready": "الخطة تحتاج استكمال بعض المتطلبات.",
            "not_ready": "الخطة غير جاهزة للتنفيذ.",
        }.get(status, "تم تقييم المهارة.")

        card = {
            "task_id": task.get("task_id"),
            "skill_id": skill_id,
            "skill_name": skill.get("name", skill_id),
            "state": state,
            "plan_status": status,
            "summary": summary,
            "execution_started": False,
        }

        assessment = plan.get("assessment") or {}
        analysis = assessment.get("analysis") or {}

        return {
            "task_card": card,
            "assessment": {
                "status": status,
                "reasons": [str(x)[:500] for x in reasons[:15]],
                "stages": plan.get("stages", [])[:30],
                "commands": plan.get("commands", [])[:30],
                "environment": assessment.get("environment", {}),
                "compatibility": assessment.get("compatibility", {}),
                "inputs": analysis.get("inputs", []),
                "outputs": analysis.get("outputs", []),
            },
            "approval_required": state == "awaiting_approval",
            "execution_started": False,
            "executed_skill_code": False,
            "installed_anything": False,
        }

'''
candidate = source.replace(anchor, handlers + anchor, 1)

# Update the prompt by locating the actual write_project_file line.
lines = candidate.splitlines(keepends=True)
matches = [
    i for i, line in enumerate(lines)
    if "write_project_file:" in line
]
if len(matches) != 1:
    raise SystemExit(
        f"STOP: Expected one write_project_file prompt line, found {len(matches)}."
    )

i = matches[0]
indent = re.match(r"^\s*", lines[i]).group(0)
addition = (
    indent + "- list_installed_skills: عرض المهارات المثبتة.\n"
    + indent + "- assess_skill_for_task: تقييم مهارة وبناء خطة دون تشغيل كودها.\n"
    + indent + "لا تعتبر التقييم موافقة على الخطة أو إذنًا بالتنفيذ.\n"
    + indent + "لا تدّعِ بدء التنفيذ عند إنشاء بطاقة التقييم.\n"
)
lines.insert(i + 1, addition)
candidate = "".join(lines)

# Replace the chat call and response.
pattern = re.compile(
    r'(?m)^(?P<indent>[ \t]*)answer = run_agent\(\s*'
    r'endpoint=endpoint,\s*key=key,\s*model=model,\s*'
    r'messages=request_messages\s*\)\s*'
    r'(?P=indent)self\.send_json\(200, \{"reply": answer\}\)'
)

def chat_replacement(match):
    indent = match.group("indent")
    unit = indent + "    "
    return (
        indent + "answer = run_agent(\n"
        + unit + "endpoint=endpoint,\n"
        + unit + "key=key,\n"
        + unit + "model=model,\n"
        + unit + "messages=request_messages,\n"
        + unit + "extra_handlers={\n"
        + unit + '    "list_installed_skills": self.agent_list_installed_skills,\n'
        + unit + '    "assess_skill_for_task": self.agent_assess_skill_for_task,\n'
        + unit + "}\n"
        + indent + ")\n"
        + indent + "if isinstance(answer, dict):\n"
        + unit + "return self.send_json(200, {\n"
        + unit + '    "reply": answer.get("reply", ""),\n'
        + unit + '    "task_cards": answer.get("task_cards", []),\n'
        + unit + "})\n"
        + indent + "return self.send_json(200, {\n"
        + unit + '    "reply": answer,\n'
        + unit + '    "task_cards": [],\n'
        + unit + "})"
    )

candidate, count = pattern.subn(chat_replacement, candidate)
if count != 1:
    raise SystemExit(f"STOP: Expected one chat call, found {count}.")

# Validate the complete candidate before touching the original.
ast.parse(candidate)

backup = Path(
    "backup/server-before-agent-tools-"
    + datetime.now().strftime("%Y%m%dT%H%M%S") + ".py"
)
backup.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(path, backup)

path.write_text(candidate, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("SERVER PATCH: PASS")
print("BACKUP:", backup)
print("HANDLER: list_installed_skills")
print("HANDLER: assess_skill_for_task")
print("CHAT: task_cards enabled")
print("SKILL EXECUTION: NOT ENABLED")
