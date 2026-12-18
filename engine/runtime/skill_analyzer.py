"""Evidence-based skill analyzer. Never executes skill instructions."""
import re
import posixpath
from urllib.parse import unquote, urlsplit

try:
    from .skill_reader import read_skill
except ImportError:
    from skill_reader import read_skill


DEPENDENCY_PATTERNS = [
    ("ffmpeg", r"\bffmpeg\b"),
    ("python", r"\bpython(?:3)?\b"),
    ("pip", r"\bpip(?:3)?\s+install\b"),
    ("numpy", r"\bnumpy\b"),
    ("playwright", r"\bplaywright\b"),
    ("chromium", r"\bchromium\b"),
    ("faster-whisper", r"\bfaster[-_]whisper\b"),
    ("node.js", r"\bnode(?:\.js)?\b"),
    ("npm", r"\bnpm\b"),
    ("git", r"\bgit\b"),
    ("docker", r"\bdocker\b"),
    ("blender", r"\bblender\b"),
    ("java", r"\bjava\b"),
    ("rust", r"\bcargo\b|\brustc\b"),
]

LABEL_PATTERN = re.compile(
    r"(?i)(?<![\w-])"
    r"(input|inputs|required input|user input|"
    r"output|outputs|result|deliverable|"
    r"المدخلات|المدخل|المخرجات|المخرج|النتيجة)"
    r"\s*:\s*"
)

GATE_PATTERN = re.compile(
    r"\b(?:ask the user|ask user to|"
    r"wait for the user|wait until the user|"
    r"user approval|user confirmation|"
    r"confirm with the user|obtain user approval|"
    r"the user must approve|"
    r"do not proceed until the user|"
    r"unless the user confirms)\b"
    r"|(?:اسأل المستخدم|انتظر تأكيد المستخدم|"
    r"انتظر موافقة المستخدم|بموافقة المستخدم)",
    re.I,
)

QUALITY_PATTERN = re.compile(
    r"\b(?:must pass|must be verified|"
    r"must be checked|must meet|"
    r"ensure that|verify that|"
    r"do not proceed unless|"
    r"quality bar|acceptance criteria)\b"
    r"|(?:يجب اجتياز|يجب التحقق|"
    r"معايير القبول|لا تنتقل قبل)",
    re.I,
)

COMMAND_PATTERN = re.compile(
    r"^\s*(?:\$|>)?\s*"
    r"(?:python(?:3)?|pip(?:3)?|ffmpeg|playwright|"
    r"npm|npx|node|git|docker|blender|cargo|rustc)\b",
    re.I,
)


def _frontmatter(text):
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    result = {}
    for line in parts[1].splitlines():
        match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*?)\s*$", line)
        if match:
            result[match.group(1).lower()] = match.group(2).strip().strip("\"'")
    return result


def _source_lines(files, markdown_only=False):
    result = []
    for file in files:
        path = file.get("path", "unknown")
        if file.get("kind") != "text":
            continue
        if markdown_only and not path.lower().endswith(".md"):
            continue
        for number, line in enumerate(file.get("content", "").splitlines(), 1):
            stripped = line.strip()
            if stripped:
                result.append({
                    "source": path,
                    "line": number,
                    "text": stripped,
                })
    return result


def _extract_labeled(text, source, line):
    found = []
    matches = list(LABEL_PATTERN.finditer(text))

    for index, match in enumerate(matches):
        label = match.group(1).lower()
        value_start = match.end()
        value_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        value = text[value_start:value_end].strip(" \t-;,.")

        if not value:
            continue

        is_input = label in {
            "input", "inputs", "required input", "user input",
            "المدخل", "المدخلات",
        }

        found.append({
            "value": value,
            "source": source,
            "line": line,
            "confidence": "explicit",
            "type": "input" if is_input else "output",
        })

    return found


def _extract_section_labeled(skill_lines):
    found = []
    section_pattern = re.compile(
        r"^(#{1,6})\s+"
        r"(input|inputs|required input|user input|"
        r"output|outputs|result|deliverable|"
        r"المدخلات|المدخل|المخرجات|المخرج|النتيجة)"
        r"\s*[:：]?\s*$",
        re.I,
    )
    list_pattern = re.compile(
        r"^\s*(?:[-*+]\s+|\d+[.)]\s+)(.+?)\s*$"
    )

    for index, item in enumerate(skill_lines):
        heading = section_pattern.match(item["text"].strip())
        if not heading:
            continue

        label = heading.group(2).lower()
        is_input = label in {
            "input", "inputs", "required input", "user input",
            "المدخل", "المدخلات",
        }
        heading_level = len(heading.group(1))

        for following in skill_lines[index + 1:]:
            text = following["text"].strip()

            next_heading = re.match(r"^(#{1,6})\s+", text)
            if next_heading and len(next_heading.group(1)) <= heading_level:
                break

            if not text or text.startswith("```"):
                continue

            match = list_pattern.match(text)
            if not match:
                continue

            value = match.group(1).strip().rstrip(" ,;.")
            if not value:
                continue

            requirement = "unspecified"
            if is_input:
                if re.search(r"\boptional\b", value, re.I):
                    requirement = "optional"
                elif re.search(r"\bpreferred\b", value, re.I):
                    requirement = "recommended"
                elif re.search(r"\b(?:required|must)\b", value, re.I):
                    requirement = "required"
                elif re.match(r"narration audio\b", value, re.I):
                    requirement = "required"

            found.append({
                "value": value,
                "source": following["source"],
                "line": following["line"],
                "confidence": "explicit_section",
                "type": "input" if is_input else "output",
                "requirement": requirement,
            })

    return found

def _extract_dependencies(lines):
    grouped = {}
    for item in lines:
        for name, pattern in DEPENDENCY_PATTERNS:
            if re.search(pattern, item["text"], re.I):
                entry = grouped.setdefault(name, {
                    "name": name,
                    "evidence": [],
                    "sources": [],
                    "status": "mentioned_not_verified",
                })
                evidence = {
                    "text": item["text"],
                    "source": item["source"],
                    "line": item["line"],
                }
                if evidence not in entry["evidence"]:
                    entry["evidence"].append(evidence)
                if item["source"] not in entry["sources"]:
                    entry["sources"].append(item["source"])
    return list(grouped.values())


def _extract_stages(skill_lines):
    stages = []
    section_level = None
    section_kind = None

    section_patterns = [
        ("workflow", r"^(?:workflow|سير العمل)(?:\s|$|[:：])"),
        ("pipeline", r"^(?:pipeline|خط الإنتاج|مسار العمل)(?:\s|$|[:：])"),
        ("stages", r"^(?:stages?|المراحل)(?:\s|$|[:：])"),
        ("steps", r"^(?:steps?|الخطوات|خطوات العمل)(?:\s|$|[:：])"),
    ]

    heading_pattern = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
    numbered_heading = re.compile(
        r"^(?:\d+[\).:]?\s+|step\s+\d+\b|phase\s+\d+\b)",
        re.I,
    )
    numbered_list = re.compile(r"^\s*\d+[.)]\s+(.+?)\s*$")

    for item in skill_lines:
        text = item["text"].strip()
        heading = heading_pattern.match(text)

        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()

            matched_section = None
            for kind, pattern in section_patterns:
                if re.match(pattern, title, re.I):
                    matched_section = kind
                    break

            if matched_section:
                section_level = level
                section_kind = matched_section
                continue

            if section_level is not None and level <= section_level:
                section_level = None
                section_kind = None
                continue

            if section_kind and numbered_heading.match(title):
                stages.append({
                    "title": title,
                    "source": item["source"],
                    "line": item["line"],
                    "confidence": "heading_detected",
                })

            continue

        if section_kind in {"workflow", "pipeline", "stages", "steps"}:
            list_match = numbered_list.match(text)
            if list_match:
                stages.append({
                    "title": text.strip(),
                    "source": item["source"],
                    "line": item["line"],
                    "confidence": "list_item_detected",
                })

    return stages

def _extract_commands(skill_lines):
    commands = []
    for item in skill_lines:
        text = item["text"]
        if COMMAND_PATTERN.match(text):
            candidate = text.strip().strip("`")
            record = {
                "command": candidate,
                "source": item["source"],
                "line": item["line"],
                "executed": False,
                "requires_review": True,
            }
            if record not in commands:
                commands.append(record)
    return commands


REFERENCE_PATTERNS = (
    re.compile(r"!?\[[^\]]*\]\(\s*<?([^\s)>]+)>?"),
    re.compile(r"(?im)^\s*\[[^\]]+\]:\s*<?([^\s>]+)>?"),
    re.compile(r"""(?i)\b(?:src|href)\s*=\s*["']([^"']+)["']"""),
)


def _resolve_skill_references(files):
    inventory = {
        item.get("path"): item
        for item in files
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    references = []
    unresolved = []
    non_text = []
    seen = set()

    for source in files:
        if not isinstance(source, dict) or source.get("kind") != "text":
            continue
        source_path = source.get("path", "")
        content = source.get("content", "")
        if not isinstance(content, str):
            continue

        for pattern in REFERENCE_PATTERNS:
            for match in pattern.finditer(content):
                raw = match.group(1).strip().strip("<>").strip()
                if not raw:
                    continue
                parsed = urlsplit(raw)
                if parsed.scheme or parsed.netloc or raw.startswith(("#", "//")):
                    continue
                target = unquote(parsed.path).replace("\\", "/")
                if not target:
                    continue

                normalized = posixpath.normpath(
                    posixpath.join(posixpath.dirname(source_path), target)
                )
                key = (source_path, normalized)
                if key in seen:
                    continue
                seen.add(key)

                if normalized == ".." or normalized.startswith("../") or normalized.startswith("/"):
                    record = {"source": source_path, "target": raw, "status": "unsafe_path"}
                    references.append(record)
                    unresolved.append(record)
                    continue

                entry = inventory.get(normalized)
                if entry is None:
                    prefix = normalized.rstrip("/") + "/"
                    is_directory = any(
                        isinstance(path, str) and path.startswith(prefix)
                        for path in inventory
                    )
                    status = "directory_present" if is_directory else "missing"
                else:
                    status = entry.get("kind", "unknown")

                record = {"source": source_path, "target": normalized, "status": status}
                references.append(record)

                if status in {"missing", "oversize", "text_limit", "excluded_sensitive", "unknown"}:
                    unresolved.append(record)
                elif status == "binary":
                    non_text.append(record)

    return references, unresolved, non_text


def analyze_skill_data(data):
    """Analyze reader output without executing or installing anything."""
    if not isinstance(data, dict) or not data.get("ok"):
        return {"ok": False, "error": "Valid skill reader data is required"}

    files = data.get("files", [])
    if not isinstance(files, list):
        return {"ok": False, "error": "Invalid skill file list"}

    all_lines = _source_lines(files)
    skill_md = data.get("skill_md", "")
    metadata = _frontmatter(skill_md)

    skill_file_lines = [
        item for item in all_lines
        if item["source"].lower().endswith("/skill.md")
        or item["source"].lower() == "skill.md"
    ]

    labeled = []
    for item in skill_file_lines:
        labeled.extend(_extract_labeled(
            item["text"], item["source"], item["line"]
        ))

    labeled.extend(_extract_section_labeled(skill_file_lines))

    deduplicated = []
    seen_labels = set()
    for item in labeled:
        key = (
            item["type"],
            item["value"],
            item["source"],
            item["line"],
        )
        if key not in seen_labels:
            seen_labels.add(key)
            deduplicated.append(item)

    labeled = deduplicated

    inputs = [
        {key: value for key, value in item.items() if key != "type"}
        for item in labeled if item["type"] == "input"
    ]
    outputs = [
        {key: value for key, value in item.items() if key != "type"}
        for item in labeled if item["type"] == "output"
    ]

    references, unresolved_references, non_text_references = _resolve_skill_references(files)

    dependencies = _extract_dependencies(all_lines)

    optional_pattern = re.compile(
        r"(?i)\b(?:optional|optionally|if installed|when installed|"
        r"when available|if available|not mandatory|not required|"
        r"otherwise|fallback)\b"
    )
    required_pattern = re.compile(
        r"(?i)\b(?:required|must install|must be installed|"
        r"mandatory|requires)\b"
    )

    for dependency in dependencies:
        name = dependency["name"]
        evidence_text = " ".join(
            item["text"] for item in dependency.get("evidence", [])
        )

        if optional_pattern.search(evidence_text):
            requirement = "optional"
        elif required_pattern.search(evidence_text):
            requirement = "explicitly_required"
        elif (
            name == "python"
            and re.search(r"(?i)python\s+3\.10\+.*included project tools", evidence_text)
        ):
            requirement = "explicitly_required"
        else:
            requirement = "unspecified"

        dependency["requirement"] = requirement
        dependency["confidence"] = (
            "explicit" if requirement == "explicitly_required"
            else "documented_optional" if requirement == "optional"
            else "mentioned"
        )

    dependency_assessment = {
        "explicit": [
            item for item in dependencies
            if item["requirement"] == "explicitly_required"
        ],
        "optional": [
            item for item in dependencies
            if item["requirement"] == "optional"
        ],
        "unverified": [
            item for item in dependencies
            if item["requirement"] == "unspecified"
        ],
        "unknown": (
            "Not established by the available skill documentation."
        ),
    }

    gates = []
    quality_checks = []

    for item in skill_file_lines:
        text = item["text"]
        if text.startswith("#") or text.startswith("```"):
            continue

        if GATE_PATTERN.search(text):
            gates.append({
                "instruction": text,
                "source": item["source"],
                "line": item["line"],
                "requires_user_attention": True,
            })

        if QUALITY_PATTERN.search(text):
            quality_checks.append({
                "check": text,
                "source": item["source"],
                "line": item["line"],
            })

    read_complete = data.get("read_complete") is True
    incomplete_reasons = data.get("incomplete_reasons", [])
    if not isinstance(incomplete_reasons, list):
        incomplete_reasons = ["invalid_reader_completeness_metadata"]
        read_complete = False

    if unresolved_references:
        read_complete = False
        incomplete_reasons = list(incomplete_reasons) + [
            "unresolved_reference:" + item["target"]
            for item in unresolved_references
        ]

    warnings = []
    if unresolved_references:
        warnings.append("One or more local skill references are missing or unreadable.")
    if non_text_references:
        warnings.append("One or more referenced assets are non-text and require separate inspection.")
    if not read_complete:
        warnings.append("Skill reading is incomplete; execution planning must be blocked.")
    if data.get("truncated"):
        warnings.append("Skill reading was truncated; analysis may be incomplete.")
    if data.get("errors"):
        warnings.append("Some skill files could not be read.")
    if not inputs:
        warnings.append("No explicit input declaration was detected.")
    if not outputs:
        warnings.append("No explicit output declaration was detected.")
    if not dependencies:
        warnings.append(
            "No known software dependency was detected; this does not prove none are required."
        )

    stages = _extract_stages(skill_file_lines)
    stage_documentation = []

    for index, stage in enumerate(stages[:100]):
        stage_source = stage.get("source", "")
        try:
            stage_line = int(stage.get("line"))
        except (TypeError, ValueError):
            stage_line = 0

        later_lines = [
            int(other.get("line"))
            for other in stages[index + 1:]
            if other.get("source") == stage_source
            and str(other.get("line", "")).isdigit()
            and int(other.get("line")) > stage_line
        ]
        next_line = min(later_lines) if later_lines else None

        block = [
            item for item in skill_file_lines
            if item["source"] == stage_source
            and int(item["line"]) >= stage_line
            and (next_line is None or int(item["line"]) < next_line)
        ][:40]

        block_text = "\n".join(item["text"] for item in block)[:5000]
        stage_documentation.append({
            "stage_id": f"stage_{index + 1:03d}",
            "title": str(stage.get("title", ""))[:300],
            "source": str(stage_source)[:500],
            "line": stage.get("line"),
            "end_line": block[-1]["line"] if block else stage.get("line"),
            "text": block_text,
        })

    return {
        "ok": True,
        "skill_id": data.get("skill_id"),
        "metadata": metadata,
        "description": metadata.get("description"),
        "compatibility": metadata.get("compatibility"),
        "inputs": inputs,
        "outputs": outputs,
        "dependencies": dependencies,
        "dependency_assessment": dependency_assessment,
        "stages": stages,
        "stage_documentation": stage_documentation,
        "commands": _extract_commands(skill_file_lines),
        "user_gates": gates,
        "quality_checks": quality_checks,
        "file_count": data.get("file_count", len(files)),
        "truncated": bool(data.get("truncated")),
        "read_complete": read_complete,
        "incomplete_reasons": incomplete_reasons,
        "reader_errors": data.get("errors", []),
        "references": references,
        "unresolved_references": unresolved_references,
        "non_text_references": non_text_references,
        "warnings": warnings,
        "safety": {
            "code_executed": False,
            "commands_executed": False,
            "dependencies_installed": False,
            "automatic_approval": False,
        },
    }


def analyze_skill(skill_id):
    data = read_skill(skill_id)
    return analyze_skill_data(data)
