#!/usr/bin/env python3
"""RA7IM Termux bridge: a GitHub-Issue task relay with a strict action allowlist.

No inbound network listener is opened on the phone. Keep the token in
RA7IM_BRIDGE_TOKEN; never put it in source files or issue comments.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OWNER = "m48259934-cpu"
REPO = "RA7IM-Android"
ISSUE = 1
OWNER_ID = 356636456
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "storage" / "termux_bridge_state.json"
POLL_SECONDS = 8
MAX_OUTPUT = 12000
MARKER = "RA7IM-BRIDGE"

ACTIONS = {
    "health": "Show Termux and project environment details.",
    "git_status": "Show current Git branch and working-tree status.",
    "check_diff": "Run git diff --check (whitespace/conflict-marker check).",
    "compile": "Compile Python source without executing project code.",
    "tests": "Run the repository unittest suite.",
}


def api(path: str, token: str, method: str = "GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "RA7IM-Termux-Bridge/1.0",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read()
        return json.loads(raw.decode("utf-8")) if raw else None


def run(args, timeout=600):
    completed = subprocess.run(
        args, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )
    output = completed.stdout or "(no output)"
    return completed.returncode, output[-MAX_OUTPUT:]


def perform(action: str):
    if action == "health":
        lines = [
            f"Python: {sys.version.split()[0]}",
            f"Platform: {sys.platform}",
            f"Project: {ROOT}",
        ]
        for command in ("git", "ffmpeg", "node", "java"):
            found = subprocess.run(
                ["sh", "-c", f"command -v {command}"],
                cwd=ROOT, text=True, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, check=False,
            )
            lines.append(f"{command}: {found.stdout.strip() or 'not found'}")
        code, output = run(["git", "status", "--short", "--branch"], timeout=30)
        lines += ["Git status:", output]
        return code, "\n".join(lines)

    if action == "git_status":
        return run(["git", "status", "--short", "--branch"], timeout=30)

    if action == "check_diff":
        return run(["git", "diff", "--check"], timeout=30)

    if action == "compile":
        return run([
            sys.executable, "-m", "compileall", "-q",
            "assistant", "engine", "tool", "tests",
        ], timeout=180)

    if action == "tests":
        return run([
            sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v",
        ], timeout=900)

    raise ValueError("Action is not allowlisted")


def load_last_id():
    try:
        return int(json.loads(STATE.read_text(encoding="utf-8")).get("last_comment_id", 0))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 0


def save_last_id(comment_id: int):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps({"last_comment_id": comment_id}), encoding="utf-8")
    temp.replace(STATE)


def post_result(token: str, task_id: int, action: str, status: str, output: str):
    body = (
        f"**{MARKER} RESULT**\n\n"
        f"- Task comment: `{task_id}`\n"
        f"- Action: `{action}`\n"
        f"- Exit code: `{status}`\n\n"
        f"```text\n{output[:MAX_OUTPUT]}\n```"
    )
    api(f"/issues/{ISSUE}/comments", token, "POST", {"body": body})


def main():
    token = os.environ.get("RA7IM_BRIDGE_TOKEN", "").strip()
    if not token:
        print("Set RA7IM_BRIDGE_TOKEN to a fine-grained GitHub token (Issues: read/write).", file=sys.stderr)
        raise SystemExit(2)

    print(f"RA7IM bridge active for {OWNER}/{REPO} issue #{ISSUE}. Ctrl+C to stop.")
    print("Allowed actions:", ", ".join(ACTIONS))
    last_id = load_last_id()

    while True:
        try:
            comments = api(f"/issues/{ISSUE}/comments?per_page=100&sort=asc", token)
            for comment in comments:
                comment_id = int(comment["id"])
                if comment_id <= last_id:
                    continue
                last_id = comment_id
                save_last_id(last_id)

                # Only commands written by the repository owner are accepted.
                if int(comment.get("user", {}).get("id", -1)) != OWNER_ID:
                    continue

                body = comment.get("body") or ""
                if not body.startswith(MARKER + " "):
                    continue

                try:
                    payload = json.loads(body[len(MARKER) + 1:])
                    action = payload.get("action")
                    if payload.get("version") != 1 or action not in ACTIONS:
                        raise ValueError("Unsupported bridge request or version")
                    print(f"Running approved allowlisted action: {action}", flush=True)
                    code, output = perform(action)
                    post_result(token, comment_id, action, str(code), output)
                except Exception as exc:
                    post_result(token, comment_id, "rejected", "ERROR", str(exc))

        except urllib.error.HTTPError as exc:
            print(f"GitHub API error: HTTP {exc.code}", file=sys.stderr, flush=True)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"Connection error: {exc}", file=sys.stderr, flush=True)

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nRA7IM bridge stopped.")
