import re
import platform
from pathlib import PurePosixPath


PLATFORM_PATTERNS = {
    "android": r"\bandroid\s+(?:is\s+)?supported\b|\bsupports?\s+android\b",
    "termux": r"\btermux\s+(?:is\s+)?supported\b|\bsupports?\s+termux\b",
    "linux": r"\blinux\s+(?:is\s+)?supported\b|\bsupports?\s+linux\b",
    "windows": r"\bwindows\s+(?:is\s+)?supported\b|\bsupports?\s+windows\b",
    "macos": r"\bmacos\s+(?:is\s+)?supported\b|\bsupports?\s+macos\b",
}

RISK_PATTERNS = [
    ("subprocess", r"\bsubprocess\b|\bPopen\s*\(",
     "The skill launches external processes."),
    ("browser", r"\bplaywright\b|\bchromium\b",
     "Browser runtime compatibility needs verification."),
    ("ffmpeg", r"\bffmpeg\b|\bffprobe\b",
     "Media tools are required."),
    ("absolute_linux_path", r"""['"]/(?:usr|opt|bin|lib|etc)/""",
     "The skill may depend on Linux-specific absolute paths."),
    ("platform_specific", r"\bsys\.platform\b|\bplatform\.system\b",
     "The skill contains platform-dependent logic."),
    ("network", r"\brequests\.(?:get|post|put|delete)\s*\(|"
                r"\burllib\.request\.urlopen\s*\(|"
                r"\bsocket\.create_connection\s*\(",
     "The skill may access external network resources."),
    ("gpu", r"\bcuda\b|\bcudnn\b|\brocm\b|\bmetal\b",
     "GPU or accelerator compatibility may be required."),
]


def _lines(files):
    result = []
    for item in files:
        if item.get("kind") != "text":
            continue
        path = str(item.get("path", ""))
        for number, line in enumerate(item.get("content", "").splitlines(), 1):
            result.append((path, number, line))
    return result


def _file_map(files):
    return {
        str(PurePosixPath(str(item.get("path", "")).replace("\\", "/")))
        for item in files if item.get("path")
    }


def _reference_checks(lines, file_paths):
    checks = []
    seen = set()
    pattern = re.compile(
        r"""(?<![A-Za-z0-9_])((?:references|assets|scripts)/[A-Za-z0-9_./-]+)"""
    )

    for source, number, line in lines:
        for match in pattern.findall(line):
            target = match.rstrip(".,;:)]}'\"")
            if not target or target in seen:
                continue
            seen.add(target)

            normalized = str(PurePosixPath(target)).rstrip("/")
            exists = (
                normalized in file_paths
                or any(path.startswith(normalized + "/") for path in file_paths)
            )

            checks.append({
                "path": target,
                "exists": exists,
                "source": source,
                "line": number,
                "status": "found" if exists else "missing",
            })

    return checks


def _dependency_checks(environment, current_system=None):
    raw = environment.get("dependencies", [])
    checks = []

    if isinstance(raw, dict):
        raw = [
            {"name": name, **(details if isinstance(details, dict) else {})}
            for name, details in raw.items()
        ]

    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue

            status = item.get("status", "unknown")
            name = item.get("name", "unknown")
            verification = item.get("verification_status", "legacy")
            operational = item.get("operational")

            runtime_status = status

            # A confirmed probe failure is different from an unverified dependency.
            if status == "available" and operational is False:
                runtime_status = "failed"

            # Discovery alone does not prove operational readiness.
            elif status == "available" and operational is not True:
                runtime_status = "unverified"

            checks.append({
                "name": name,
                "status": status,
                "requirement": item.get("requirement", "unspecified"),
                "confidence": item.get("confidence", "mentioned"),
                "evidence": item.get("evidence", []),
                "runtime_status": runtime_status,
                "available": runtime_status == "available",
                "discovery_status": item.get("discovery_status"),
                "verification_status": verification,
                "operational": operational,
                "path": item.get("details") or item.get("path"),
                "version": item.get("version"),
                "probe": item.get("probe"),
            })

    return checks


def _platform_assessment(lines):
    current = platform.system().lower()
    machine = platform.machine().lower()
    text = "\n".join(line for _, _, line in lines).lower()

    documented = [
        name for name, pattern in PLATFORM_PATTERNS.items()
        if re.search(pattern, text)
    ]

    independence_patterns = [
        r"\bplatform[\s-]*independent\b",
        r"\bcross[\s-]*platform\b",
        r"\bplatform[\s-]*agnostic\b",
        r"\bos[\s-]*independent\b",
        r"\boperating[\s-]*system[\s-]*independent\b",
        r"\bworks?\s+on\s+any\s+platform\b",
    ]

    independence_negation = re.compile(
        r"\b(?:not|never|isn't|is\s+not|does\s+not|doesn't)\b"
        r"[^.!?\n]{0,60}"
        r"\b(?:platform[\s-]*independent|cross[\s-]*platform|"
        r"platform[\s-]*agnostic|os[\s-]*independent|"
        r"operating[\s-]*system[\s-]*independent)\b",
        re.I,
    )

    independent = any(
        re.search(pattern, text)
        for pattern in independence_patterns
    ) and not independence_negation.search(text)

    if independent or current in documented:
        status = "compatible"
    else:
        status = "unknown"

    evidence = [
        {
            "kind": "runtime_platform",
            "value": current,
            "machine": machine,
        },
        {
            "kind": "explicit_support",
            "value": documented,
        },
    ]

    if independent:
        evidence.append({
            "kind": "explicit_platform_independence",
            "value": True,
        })

    return {
        "current_system": current,
        "machine": machine,
        "documented_platforms": documented,
        "platform_independent": independent,
        "status": status,
        "evidence": evidence,
    }

def _risk_checks(lines):
    findings = []
    seen = set()

    for source, number, line in lines:
        for name, pattern, description in RISK_PATTERNS:
            if name in seen:
                continue
            if re.search(pattern, line, re.IGNORECASE):
                seen.add(name)
                findings.append({
                    "risk": name,
                    "description": description,
                    "source": source,
                    "line": number,
                    "status": "needs_review",
                })

    return findings


def evaluate_compatibility(analysis, environment, skill_data):
    if not isinstance(analysis, dict) or not analysis.get("ok"):
        return {
            "ok": False,
            "status": "unknown",
            "reasons": ["Skill analysis is unavailable or invalid."],
        }

    environment = environment if isinstance(environment, dict) else {}
    skill_data = skill_data if isinstance(skill_data, dict) else {}

    files = skill_data.get("files", [])
    files = files if isinstance(files, list) else []

    lines = _lines(files)
    file_paths = _file_map(files)

    references = _reference_checks(lines, file_paths)
    platform_result = _platform_assessment(lines)
    dependencies = _dependency_checks(environment, platform_result["current_system"])
    risks = _risk_checks(lines)

    missing_references = [x for x in references if not x["exists"]]
    required_dependencies = [
        x for x in dependencies
        if x.get("requirement") == "explicitly_required"
    ]
    optional_dependencies = [
        x for x in dependencies
        if x.get("requirement") == "optional"
    ]
    unspecified_dependencies = [
        x for x in dependencies
        if x.get("requirement") == "unspecified"
    ]

    missing_dependencies = [
        x for x in required_dependencies if x["status"] == "missing"
    ]
    unknown_dependencies = [
        x for x in dependencies
        if x.get("requirement") != "optional"
        and x.get("runtime_status") in ("unknown", "unverified")
    ]
    failed_dependencies = [
        x for x in required_dependencies
        if x.get("runtime_status") == "failed"
    ]
    unsupported_dependencies = [
        x for x in required_dependencies
        if x.get("runtime_status") == "unsupported"
    ]

    reasons = []

    if missing_references:
        reasons.append("One or more referenced skill files are missing.")
    if missing_dependencies:
        reasons.append("One or more required dependencies are unavailable.")
    if unknown_dependencies:
        reasons.append(
            "Some dependencies were discovered but their operational status "
            "has not been verified."
        )
    if failed_dependencies:
        reasons.append(
            "One or more discovered dependencies failed their operational checks."
        )
    if unsupported_dependencies:
        reasons.append("Some installed dependencies do not support the current platform.")
    if platform_result["status"] == "unknown":
        reasons.append("Platform support is not explicitly established.")
    if risks:
        reasons.append("Platform-sensitive operations require further review.")
    if skill_data.get("truncated"):
        reasons.append("Skill files were truncated during reading.")
    if skill_data.get("errors"):
        reasons.append("The skill reader reported file errors.")

    hard_incompatible = bool(
        missing_references
        or missing_dependencies
        or failed_dependencies
        or unsupported_dependencies
    )
    uncertain = bool(
        unknown_dependencies
        or platform_result["status"] == "unknown"
        or risks
        or skill_data.get("truncated")
        or skill_data.get("errors")
    )

    if hard_incompatible:
        status = "incompatible"
    elif uncertain:
        status = "partially_compatible"
    else:
        status = "compatible"

    return {
        "ok": True,
        "status": status,
        "platform": platform_result,
        "dependencies": dependencies,
        "required_dependencies": required_dependencies,
        "optional_dependencies": optional_dependencies,
        "unspecified_dependencies": unspecified_dependencies,
        "references": references,
        "missing_references": missing_references,
        "missing_dependencies": missing_dependencies,
        "unknown_dependencies": unknown_dependencies,
        "failed_dependencies": failed_dependencies,
        "unsupported_dependencies": unsupported_dependencies,
        "risks": risks,
        "reasons": reasons,
        "statistics": {
            "files_checked": len(files),
            "references_checked": len(references),
            "dependencies_checked": len(dependencies),
            "risks_found": len(risks),
        },
        "read_only": True,
        "executed_skill_code": False,
        "installed_anything": False,
        "execution_authorized": False,
    }
