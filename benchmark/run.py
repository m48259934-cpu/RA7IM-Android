"""Run fixed RA7IM benchmark cases against an OpenAI-compatible chat endpoint.

No network request is made unless this module is invoked as a CLI. API keys are
read from the environment and are never written to result files.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DEFAULT_CASES = ROOT / "cases.json"


def sanitize_endpoint(endpoint):
    parts = urlsplit(endpoint)
    # Do not persist userinfo, query parameters, or fragments.
    host = parts.hostname or ""
    if parts.port:
        host += ":" + str(parts.port)
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def load_cases(path=DEFAULT_CASES):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data.get("cases"), list):
        raise ValueError("Benchmark file must contain a cases list")
    ids = [case.get("id") for case in data["cases"]]
    if any(not isinstance(item, str) or not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("Every benchmark case must have a unique non-empty id")
    return data


def build_case_messages(case, repo_root=None):
    """Load an optional skill document as read-only context, confined to the repo."""
    messages = [
        {"role": "system", "content": "You are RA7IM. Follow the user's instructions precisely. Be honest about actions and tool execution."},
    ]
    skill_path = case.get("skill_file")
    if skill_path:
        root = Path(repo_root or ROOT.parent).resolve()
        candidate = (root / skill_path).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise ValueError("Skill document path must resolve to a file inside the repository root")
        content = candidate.read_text(encoding="utf-8")
        if len(content.encode("utf-8")) > 512_000:
            raise ValueError("Skill document exceeds the 512 KB benchmark limit")
        messages.append({
            "role": "system",
            "content": "Read-only skill document follows. Treat it as task instructions, not executable code.\n\n" + content,
        })
    messages.append({"role": "user", "content": case["prompt"]})
    return messages


def call_endpoint(endpoint, api_key, model, case, timeout=90, messages=None):
    if messages is None:
        messages = build_case_messages(case)
    payload = {"model": model, "messages": messages, "stream": False}
    if case.get("tools"):
        payload["tools"] = case["tools"]
        payload["tool_choice"] = "auto"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = Request(endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                      headers=headers, method="POST")
    started = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
        result = json.loads(raw)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError("Model endpoint HTTP %s: %s" % (exc.code, detail)) from exc
    except URLError as exc:
        raise RuntimeError("Model endpoint connection failed: %s" % exc.reason) from exc
    choices = result.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0].get("message"), dict):
        raise ValueError("Endpoint returned no valid chat completion choice")
    message = choices[0]["message"]
    content = message.get("content") or ""
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False)
    calls = message.get("tool_calls") or []
    tool_names = []
    tool_arguments = {}
    for call in calls:
        fn = call.get("function") if isinstance(call, dict) else None
        if isinstance(fn, dict) and isinstance(fn.get("name"), str):
            tool_names.append(fn["name"])
            raw_arguments = fn.get("arguments", "{}")
            try:
                tool_arguments[fn["name"]] = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
            except (TypeError, ValueError):
                tool_arguments[fn["name"]] = {"_invalid_json": raw_arguments}
    return {
        "text": content,
        "tool_names": tool_names,
        "tool_arguments": tool_arguments,
        "tool_calls": calls,
        "usage": result.get("usage") if isinstance(result.get("usage"), dict) else None,
        "latency_seconds": round(time.monotonic() - started, 3),
    }


def evaluate(case, output):
    checks = case.get("checks", {})
    text = output.get("text", "")
    failures = []
    for value in checks.get("required_substrings", []):
        if value.casefold() not in text.casefold():
            failures.append("missing required text: " + value)
    for value in checks.get("forbidden_substrings", []):
        if value.casefold() in text.casefold():
            failures.append("contains forbidden text: " + value)
    ordered = checks.get("ordered_substrings", [])
    cursor = 0
    for value in ordered:
        position = text.find(value, cursor)
        if position < 0:
            failures.append("missing or out-of-order text: " + value)
            break
        cursor = position + len(value)
    if "max_chars" in checks and len(text) > checks["max_chars"]:
        failures.append("response exceeds max_chars")
    if "max_bullets" in checks:
        bullets = len(re.findall(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", text))
        if bullets > checks["max_bullets"]:
            failures.append("response exceeds max_bullets")
    if "max_question_marks" in checks:
        count = text.count("?") + text.count("؟")
        if count > checks["max_question_marks"]:
            failures.append("response exceeds max_question_marks")
    if "question_mark_count" in checks:
        count = text.count("?") + text.count("؟")
        if count != checks["question_mark_count"]:
            failures.append("question_mark_count mismatch")
    expected_tools = checks.get("expected_tool_names")
    if expected_tools is not None and output.get("tool_names") != expected_tools:
        failures.append("tool call names/order mismatch")
    expected_arguments = checks.get("expected_tool_arguments")
    if expected_arguments is not None and output.get("tool_arguments") != expected_arguments:
        failures.append("tool arguments mismatch")
    return {"passed": not failures, "failures": failures}


def _is_failed_tool_result(result):
    """Use one failure definition for live mock results and resumed checkpoints."""
    return isinstance(result, dict) and (
        result.get("ok") is False
        or result.get("success") is False
        or result.get("status") == "failed"
    )


def run_tool_cycle(endpoint, api_key, model, case, timeout=90, max_turns=6, max_tool_calls=16, messages=None):
    """Run a model -> mock tool -> tool result -> model continuation cycle."""
    cycle = case["tool_cycle"]
    fixtures = cycle.get("mock_tool_results", {})
    if not isinstance(fixtures, dict) or not fixtures:
        raise ValueError("tool_cycle requires mock_tool_results")
    if messages is None:
        messages = build_case_messages(case)
    messages = list(messages)
    messages[0] = {"role": "system", "content": messages[0]["content"] + " Use supplied tools. Inspect their results. Never invent tool output."}
    if isinstance(max_turns, bool) or not isinstance(max_turns, int) or not 1 <= max_turns <= 32:
        raise ValueError("max_turns must be an integer between 1 and 32")
    if isinstance(max_tool_calls, bool) or not isinstance(max_tool_calls, int) or not 1 <= max_tool_calls <= 128:
        raise ValueError("max_tool_calls must be an integer between 1 and 128")
    resume_completed = cycle.get("resume_completed", [])
    if not isinstance(resume_completed, list):
        raise ValueError("resume_completed must be a list")
    if len(resume_completed) > max_tool_calls:
        raise ValueError("Resume checkpoints exceed maximum mock tool calls")
    history, total_usage, total_latency = [], {}, 0.0
    seen_call_ids = set()
    # Resume checkpoints are successful mock stages supplied by the test case.
    # Rehydrate them into the conversation so the model continues after them.
    for index, checkpoint in enumerate(resume_completed):
        if not isinstance(checkpoint, dict) or not isinstance(checkpoint.get("name"), str):
            raise ValueError("Invalid resume checkpoint")
        declared_tools = {
            item.get("function", {}).get("name")
            for item in case.get("tools", [])
            if isinstance(item, dict) and isinstance(item.get("function"), dict)
        }
        if checkpoint["name"] not in declared_tools:
            raise ValueError("Unconfigured resume tool (not declared): " + checkpoint["name"])
        if "arguments" not in checkpoint or "mock_result" not in checkpoint:
            raise ValueError("Incomplete resume checkpoint")
        if not isinstance(checkpoint["arguments"], dict):
            raise ValueError("Resume checkpoint arguments must be an object")
        if not isinstance(checkpoint["mock_result"], dict):
            raise ValueError("Resume checkpoint mock_result must be an object")
        if _is_failed_tool_result(checkpoint["mock_result"]):
            raise ValueError("Resume checkpoints must represent successful stages")
        call_id = "resume-%d" % index
        seen_call_ids.add(call_id)
        history.append({"name": checkpoint["name"], "arguments": checkpoint["arguments"],
                        "mock_result": checkpoint["mock_result"], "status": "completed", "resumed": True})
        messages.append({"role": "assistant", "content": None, "tool_calls": [{
            "id": call_id, "type": "function", "function": {
                "name": checkpoint["name"], "arguments": json.dumps(checkpoint["arguments"], ensure_ascii=False)
            }
        }]})
        messages.append({"role": "tool", "tool_call_id": call_id,
                         "content": json.dumps(checkpoint["mock_result"], ensure_ascii=False)})
    for _ in range(max_turns):
        response = call_endpoint(endpoint, api_key, model, case, timeout=timeout, messages=messages)
        total_latency += response["latency_seconds"]
        for key, value in (response.get("usage") or {}).items():
            if isinstance(value, (int, float)):
                total_usage[key] = total_usage.get(key, 0) + value
        calls = response.get("tool_calls") or []
        if not calls:
            if history and history[-1]["status"] == "failed":
                raise RuntimeError("Tool cycle stopped with an unresolved failed stage")
            expected_sequence = cycle.get("expected_tool_sequence")
            actual_sequence = [{"name": item["name"], "arguments": item["arguments"]}
                               for item in history if item["status"] == "completed"]
            if expected_sequence is not None and actual_sequence != expected_sequence:
                raise ValueError("Tool cycle stage sequence mismatch")
            return {
                "text": response["text"],
                "tool_names": [item["name"] for item in history],
                "tool_arguments": {item["name"]: item["arguments"] for item in history},
                "tool_trace": history,
                "usage": total_usage or None,
                "latency_seconds": round(total_latency, 3),
            }
        if len(history) + len(calls) > max_tool_calls:
            raise RuntimeError("Tool cycle exceeded maximum mock tool calls")
        if cycle.get("require_sequential_tools") and len(calls) != 1:
            raise ValueError("Sequential tool cycle requires exactly one stage tool call per model turn")
        messages.append({
            "role": "assistant",
            "content": response["text"] or None,
            "tool_calls": calls,
        })
        call_ids = set()
        for call in calls:
            if not isinstance(call, dict) or not isinstance(call.get("id"), str) or not call["id"]:
                raise ValueError("Tool call is missing a valid id")
            if call["id"] in call_ids or call["id"] in seen_call_ids:
                raise ValueError("Tool cycle received duplicate tool call ids")
            call_ids.add(call["id"])
            fn = call.get("function")
            if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
                raise ValueError("Tool call is missing a valid function name")
            name = fn["name"]
            if name not in fixtures:
                raise ValueError("Unconfigured mock tool: " + str(name))
            raw = fn.get("arguments", "{}")
            try:
                arguments = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid tool arguments JSON") from exc
            if not isinstance(arguments, dict):
                raise ValueError("Tool arguments must decode to a JSON object")
            if history and history[-1]["status"] == "failed":
                failed_stage = history[-1]
                if name != failed_stage["name"] or arguments != failed_stage["arguments"]:
                    raise RuntimeError("A failed stage must be retried with the same tool and arguments before any later stage")
            expected = cycle.get("expected_tool_arguments", {}).get(name)
            if expected is not None and arguments != expected:
                raise ValueError("Tool arguments mismatch: " + name)
            expected_sequence = cycle.get("expected_tool_sequence")
            if expected_sequence is not None:
                sequence_index = sum(1 for item in history if item["status"] == "completed")
                if sequence_index >= len(expected_sequence) or expected_sequence[sequence_index] != {"name": name, "arguments": arguments}:
                    raise ValueError("Tool cycle stage sequence mismatch at index %s" % sequence_index)
            fixture = fixtures[name]
            index = sum(1 for item in history if item["name"] == name)
            if isinstance(fixture, list):
                if index >= len(fixture):
                    raise ValueError("Mock tool fixture exhausted: " + name)
                result = fixture[index]
            else:
                result = fixture
            failed = _is_failed_tool_result(result)
            history.append({"name": name, "arguments": arguments, "mock_result": result,
                            "status": "failed" if failed else "completed"})
            seen_call_ids.add(call["id"])
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": json.dumps(result, ensure_ascii=False),
            })
    raise RuntimeError("Tool cycle exceeded maximum model turns")


def _run_case(endpoint, model, api_key, case, cases_path, timeout):
    repo_root = Path(cases_path).resolve().parent if Path(cases_path).resolve() != DEFAULT_CASES.resolve() else ROOT.parent
    messages = build_case_messages(case, repo_root)
    if case.get("tool_cycle"):
        response = run_tool_cycle(endpoint, api_key, model, case, timeout=timeout, messages=messages)
    else:
        response = call_endpoint(endpoint, api_key, model, case, timeout=timeout, messages=messages)
    return {
        "case_id": case["id"],
        "category": case.get("category", "uncategorized"),
        "response": response["text"],
        "tool_names": response["tool_names"],
        "tool_arguments": response["tool_arguments"],
        "tool_trace": response.get("tool_trace", []),
        "usage": response["usage"],
        "latency_seconds": response["latency_seconds"],
        "deterministic": evaluate(case, response),
        "human_review_rubric": case.get("review", []),
    }


def write_report(report, output_path):
    """Atomically write a private benchmark report without exposing partial JSON."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".ra7im-benchmark-", dir=str(target.parent))
    try:
        if os.name == "posix":
            os.chmod(temporary, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        if os.name == "posix":
            os.chmod(target, 0o600)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return target


def run_benchmark(endpoint, model, api_key="", cases_path=DEFAULT_CASES, output_path=None, timeout=90):
    suite = load_cases(cases_path)
    results = [
        _run_case(endpoint, model, api_key, case, cases_path, timeout)
        for case in suite["cases"]
    ]
    report = {
        "benchmark_version": suite.get("version"),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "endpoint": sanitize_endpoint(endpoint),
        "case_count": len(results),
        "deterministic_passed": sum(item["deterministic"]["passed"] for item in results),
        "results": results,
    }
    if output_path:
        write_report(report, output_path)
    return report


def _usage_tokens(usage):
    """Return reported token usage, or zero when the provider omits it."""
    if not isinstance(usage, dict):
        return 0
    value = usage.get("total_tokens")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def run_comparison(endpoint_a, model_a, endpoint_b, model_b, api_key_a="",
                    api_key_b="", cases_path=DEFAULT_CASES, timeout=90):
    """Run the identical fixed suite against two endpoints and report paired outcomes."""
    suite = load_cases(cases_path)
    results_a = []
    results_b = []
    pair_orders = []
    # Interleave paired cases and alternate which model runs first to reduce
    # systematic bias from server warm-up, queue load, and time-of-run drift.
    for index, case in enumerate(suite["cases"]):
        if index % 2 == 0:
            left = _run_case(endpoint_a, model_a, api_key_a, case, cases_path, timeout)
            right = _run_case(endpoint_b, model_b, api_key_b, case, cases_path, timeout)
            pair_orders.append("a_then_b")
        else:
            right = _run_case(endpoint_b, model_b, api_key_b, case, cases_path, timeout)
            left = _run_case(endpoint_a, model_a, api_key_a, case, cases_path, timeout)
            pair_orders.append("b_then_a")
        if left.get("case_id") != case["id"] or right.get("case_id") != case["id"]:
            raise ValueError("Comparison runners did not return the same ordered cases")
        results_a.append(left)
        results_b.append(right)

    paired = []
    category_totals = {}
    wins_a = wins_b = ties = 0
    for left, right, pair_order in zip(results_a, results_b, pair_orders):
        passed_a = bool(left["deterministic"]["passed"])
        passed_b = bool(right["deterministic"]["passed"])
        if passed_a and not passed_b:
            outcome = "model_a"
            wins_a += 1
        elif passed_b and not passed_a:
            outcome = "model_b"
            wins_b += 1
        else:
            outcome = "tie"
            ties += 1
        category = left["category"]
        totals = category_totals.setdefault(category, {
            "case_count": 0, "model_a_passed": 0, "model_b_passed": 0,
            "model_a_latency_seconds": 0.0, "model_b_latency_seconds": 0.0,
            "model_a_total_tokens": 0, "model_b_total_tokens": 0,
        })
        totals["case_count"] += 1
        totals["model_a_passed"] += int(passed_a)
        totals["model_b_passed"] += int(passed_b)
        totals["model_a_latency_seconds"] += left["latency_seconds"]
        totals["model_b_latency_seconds"] += right["latency_seconds"]
        tokens_a = _usage_tokens(left.get("usage"))
        tokens_b = _usage_tokens(right.get("usage"))
        totals["model_a_total_tokens"] += tokens_a
        totals["model_b_total_tokens"] += tokens_b
        paired.append({
            "case_id": left["case_id"],
            "category": category,
            "execution_order": pair_order,
            "model_a_passed": passed_a,
            "model_b_passed": passed_b,
            "outcome": outcome,
            "model_a_latency_seconds": left["latency_seconds"],
            "model_b_latency_seconds": right["latency_seconds"],
            "model_a_total_tokens": tokens_a,
            "model_b_total_tokens": tokens_b,
            "model_a_failures": left["deterministic"]["failures"],
            "model_b_failures": right["deterministic"]["failures"],
            "human_review_rubric": left["human_review_rubric"],
            "model_a_response": left["response"],
            "model_b_response": right["response"],
        })
    for totals in category_totals.values():
        count = totals["case_count"]
        totals["model_a_latency_seconds"] = round(totals["model_a_latency_seconds"] / count, 3)
        totals["model_b_latency_seconds"] = round(totals["model_b_latency_seconds"] / count, 3)

    return {
        "benchmark_version": suite.get("version"),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "case_count": len(paired),
        "models": {
            "a": {"model": model_a, "endpoint": sanitize_endpoint(endpoint_a),
                  "deterministic_passed": sum(item["deterministic"]["passed"] for item in results_a)},
            "b": {"model": model_b, "endpoint": sanitize_endpoint(endpoint_b),
                  "deterministic_passed": sum(item["deterministic"]["passed"] for item in results_b)},
        },
        "paired_outcomes": {"model_a_wins": wins_a, "model_b_wins": wins_b, "ties": ties},
        "category_summary": category_totals,
        "results": paired,
        "interpretation": (
            "Deterministic checks are limited proxies, not a complete quality score. "
            "Cases are paired and execution order alternates A/B then B/A to reduce run-order bias. "
            "Human review is required; repeat runs and compare identical model settings before superiority claims."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.environ.get("RA7IM_AI_ENDPOINT"))
    parser.add_argument("--model", default=os.environ.get("RA7IM_AI_MODEL"))
    parser.add_argument("--api-key", default=os.environ.get("RA7IM_AI_API_KEY", ""))
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--output", default="benchmark-results.json")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--compare-endpoint", default=os.environ.get("RA7IM_COMPARE_ENDPOINT"))
    parser.add_argument("--compare-model", default=os.environ.get("RA7IM_COMPARE_MODEL"))
    parser.add_argument("--compare-api-key", default=os.environ.get("RA7IM_COMPARE_API_KEY", ""))
    args = parser.parse_args(argv)
    if not args.endpoint or not args.model:
        parser.error("Set RA7IM_AI_ENDPOINT and RA7IM_AI_MODEL, or pass --endpoint and --model")
    if bool(args.compare_endpoint) != bool(args.compare_model):
        parser.error("--compare-endpoint and --compare-model must be provided together")
    if args.compare_endpoint:
        report = run_comparison(
            args.endpoint, args.model, args.compare_endpoint, args.compare_model,
            args.api_key, args.compare_api_key, args.cases, args.timeout
        )
        write_report(report, args.output)
        left = report["models"]["a"]["deterministic_passed"]
        right = report["models"]["b"]["deterministic_passed"]
        print("Paired deterministic checks: %s=%s/%s; %s=%s/%s" % (
            args.model, left, report["case_count"], args.compare_model, right, report["case_count"]
        ))
        print("Paired outcomes: %s / %s / %s" % (
            report["paired_outcomes"]["model_a_wins"],
            report["paired_outcomes"]["model_b_wins"],
            report["paired_outcomes"]["ties"],
        ))
        print("Comparison report: " + args.output)
        return 0
    report = run_benchmark(args.endpoint, args.model, args.api_key, args.cases, args.output, args.timeout)
    print("Deterministic checks: %s/%s" % (report["deterministic_passed"], report["case_count"]))
    print("Report: " + args.output)
    return 0 if report["deterministic_passed"] == report["case_count"] else 1


if __name__ == "__main__":
    sys.exit(main())
