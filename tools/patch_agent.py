import ast
from pathlib import Path
import py_compile

path = Path("tool/agent.py")
source = path.read_text(encoding="utf-8")

if "def run_agent(endpoint, key, model, messages, extra_handlers=None):" in source:
    raise SystemExit("STOP: agent patch already applied")

old_call = "def _call_model(endpoint, key, model, messages):"
new_call = "def _call_model(endpoint, key, model, messages, tools=None):"

if source.count(old_call) != 1:
    raise SystemExit("STOP: unexpected _call_model definition")

source = source.replace(old_call, new_call, 1)

old_tools = '"tools": TOOL_SCHEMAS,'
new_tools = '"tools": tools if tools is not None else TOOL_SCHEMAS,'

if source.count(old_tools) != 1:
    raise SystemExit("STOP: unexpected model tools field")

source = source.replace(old_tools, new_tools, 1)

start = source.find("def run_agent(endpoint, key, model, messages):")
if start < 0:
    raise SystemExit("STOP: run_agent definition missing")

new_run = '''def run_agent(endpoint, key, model, messages, extra_handlers=None):
    history = list(messages)
    tool_calls_used = 0
    task_cards = []
    handlers = extra_handlers or {}

    for _ in range(MAX_ROUNDS):
        message = _call_model(
            endpoint, key, model, history, tools=TOOL_SCHEMAS
        )
        calls = message.get("tool_calls") or []

        if not calls:
            answer = _message_text(message.get("content"))
            if not answer.strip():
                raise ValueError("AI returned an empty response")
            if task_cards:
                return {"reply": answer, "task_cards": task_cards}
            return answer

        if not isinstance(calls, list):
            raise ValueError("Invalid tool calls")

        if tool_calls_used + len(calls) > MAX_TOOL_CALLS:
            answer = "توقفت عملية الأدوات لحماية الجلسة من تجاوز الحد المسموح."
            return {"reply": answer, "task_cards": task_cards} if task_cards else answer

        # Preserve the complete provider message and its metadata.
        history.append(message)

        for call in calls:
            tool_calls_used += 1
            call_id = call.get("id")
            function = call.get("function") or {}
            name = function.get("name")
            raw_arguments = function.get("arguments", "{}")

            try:
                if not isinstance(call_id, str) or not call_id:
                    raise ValueError("Missing tool call ID")
                if not isinstance(raw_arguments, str):
                    raise ValueError("Invalid tool arguments")

                arguments = json.loads(raw_arguments)
                result = dispatch_tool(name, arguments, handlers)

                if name == "assess_skill_for_task" and isinstance(result, dict):
                    card = result.get("task_card")
                    if isinstance(card, dict):
                        task_id = card.get("task_id")
                        if task_id and not any(
                            item.get("task_id") == task_id
                            for item in task_cards
                        ):
                            task_cards.append(card)

                output = {"ok": True, "result": result}

            except Exception as exc:
                output = {"ok": False, "error": str(exc)[:1000]}

            serialized = json.dumps(output, ensure_ascii=False)
            if len(serialized) > MAX_RESULT_CHARS:
                serialized = json.dumps({
                    "ok": False,
                    "error": "Tool result exceeded the response size limit"
                }, ensure_ascii=False)

            history.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": serialized
            })

    answer = "وصل الوكيل إلى الحد الأقصى لجولات الوكيل. يمكنك طلب متابعة المهمة."
    return {"reply": answer, "task_cards": task_cards} if task_cards else answer
'''

candidate = source[:start] + new_run

# Parse before writing.
ast.parse(candidate)

path.write_text(candidate, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("AGENT PATCH: PASS")
print("Python syntax: PASS")
