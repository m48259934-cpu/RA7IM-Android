"""Reproducible, provider-neutral evaluation runner for RA7IM AI."""
import argparse
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .model_config import load_model_config


DEFAULT_CASES = Path(__file__).resolve().parent.parent / "evaluation" / "benchmark_v1.json"
MAX_CASES = 100
MAX_PROMPT_CHARS = 20000
MAX_RESPONSE_CHARS = 100000


def load_cases(path=DEFAULT_CASES):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Unsupported benchmark format")
    cases = data.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError("Benchmark must contain between 1 and 100 cases")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Each benchmark case must be an object")
        case_id = case.get("id")
        category = case.get("category")
        prompt = case.get("prompt")
        rubric = case.get("rubric")
        if not all(isinstance(value, str) and value.strip()
                   for value in (case_id, category, prompt, rubric)):
            raise ValueError("Case id, category, prompt, and rubric are required")
        if case_id in seen or len(case_id) > 80:
            raise ValueError("Benchmark case IDs must be unique and short")
        if len(prompt) > MAX_PROMPT_CHARS or len(rubric) > 2000:
            raise ValueError("Benchmark case exceeds its size limit")
        seen.add(case_id)
    return data


def _request_case(config, case, opener=urlopen):
    payload = {
        "model": config.model,
        "messages": [{"role": "user", "content": case["prompt"]}],
        "tools": [],
        "tool_choice": "none",
        "stream": False,
    }
    request = Request(
        config.endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": "Bearer " + config.api_key} if config.api_key else {}),
        },
        method="POST",
    )
    started = time.perf_counter()
    try:
        with opener(request, timeout=120) as response:
            raw = response.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        # Do not persist exception text: it may contain endpoint query parameters.
        return {
            "ok": False,
            "error_type": type(exc).__name__,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    try:
        result = json.loads(raw.decode("utf-8"))
        choices = result.get("choices")
        message = choices[0].get("message") if isinstance(choices, list) and choices else None
        if not isinstance(message, dict):
            raise ValueError("missing message")
        content = message.get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                part.get("text", "") for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        if not isinstance(content, str):
            raise ValueError("invalid content")
        if len(content) > MAX_RESPONSE_CHARS:
            raise ValueError("response too large")
    except (UnicodeError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return {"ok": False, "error_type": "InvalidProviderResponse", "latency_ms": latency_ms}

    calls = message.get("tool_calls") or []
    tool_names = []
    for call in calls:
        function = call.get("function") if isinstance(call, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str):
            tool_names.append(name)
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    return {
        "ok": True,
        "response": content,
        "latency_ms": latency_ms,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "tool_calls": tool_names,
    }


def write_report(report, path):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".ra7im-eval-", dir=str(target.parent))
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


def run_benchmark(config, benchmark, output_path, opener=urlopen):
    if not config.configured:
        raise ValueError("Configure RA7IM_AI_ENDPOINT and RA7IM_AI_MODEL first")
    results = []
    for case in benchmark["cases"]:
        outcome = _request_case(config, case, opener=opener)
        results.append({
            "id": case["id"],
            "category": case["category"],
            "rubric": case["rubric"],
            **outcome,
        })
    successful = [item for item in results if item["ok"]]
    latencies = [item["latency_ms"] for item in successful]
    report = {
        "benchmark_version": benchmark["version"],
        "model": config.model,
        "provider": config.provider,
        "endpoint": config.endpoint.split("?", 1)[0],
        "case_count": len(results),
        "success_count": len(successful),
        "failure_count": len(results) - len(successful),
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "results": results,
        "scoring_note": "No automatic quality score is fabricated. Grade each response against its rubric.",
    }
    write_report(report, output_path)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the RA7IM AI model benchmark")
    parser.add_argument("--cases", default=str(DEFAULT_CASES))
    parser.add_argument("--output", default="evaluation/results/latest.json")
    args = parser.parse_args(argv)
    benchmark = load_cases(args.cases)
    report = run_benchmark(load_model_config(), benchmark, args.output)
    print(json.dumps({
        "model": report["model"],
        "cases": report["case_count"],
        "succeeded": report["success_count"],
        "failed": report["failure_count"],
        "mean_latency_ms": report["mean_latency_ms"],
        "report": str(Path(args.output)),
    }, ensure_ascii=False, indent=2))
    return 0 if report["failure_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
