"""Run fixed RA7IM benchmark cases against an OpenAI-compatible chat endpoint.

No network request is made unless this module is invoked as a CLI. API keys are
read from the environment and are never written to result files.
"""
import argparse
import json
import os
import re
import sys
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


def call_endpoint(endpoint, api_key, model, case, timeout=90):
    messages = [
        {"role": "system", "content": "You are RA7IM. Follow the user's instructions precisely. Be honest about actions and tool execution."},
        {"role": "user", "content": case["prompt"]},
    ]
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


def run_benchmark(endpoint, model, api_key="", cases_path=DEFAULT_CASES, output_path=None, timeout=90):
    suite = load_cases(cases_path)
    results = []
    for case in suite["cases"]:
        response = call_endpoint(endpoint, api_key, model, case, timeout=timeout)
        results.append({
            "case_id": case["id"],
            "category": case.get("category", "uncategorized"),
            "response": response["text"],
            "tool_names": response["tool_names"],
            "tool_arguments": response["tool_arguments"],
            "usage": response["usage"],
            "latency_seconds": response["latency_seconds"],
            "deterministic": evaluate(case, response),
            "human_review_rubric": case.get("review", []),
        })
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
        Path(output_path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.environ.get("RA7IM_AI_ENDPOINT"))
    parser.add_argument("--model", default=os.environ.get("RA7IM_AI_MODEL"))
    parser.add_argument("--api-key", default=os.environ.get("RA7IM_AI_API_KEY", ""))
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--output", default="benchmark-results.json")
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args(argv)
    if not args.endpoint or not args.model:
        parser.error("Set RA7IM_AI_ENDPOINT and RA7IM_AI_MODEL, or pass --endpoint and --model")
    report = run_benchmark(args.endpoint, args.model, args.api_key, args.cases, args.output, args.timeout)
    print("Deterministic checks: %s/%s" % (report["deterministic_passed"], report["case_count"]))
    print("Report: " + args.output)
    return 0 if report["deterministic_passed"] == report["case_count"] else 1


if __name__ == "__main__":
    sys.exit(main())
