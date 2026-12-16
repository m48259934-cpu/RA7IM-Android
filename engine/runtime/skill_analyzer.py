"""Evidence-based skill analyzer. Never executes skill instructions."""
import re
import json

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
            # A section belongs to its source document only; never absorb
            # list items from the next referenced file.
            if following["source"] != item["source"]:
                break

            text = following["text"].strip()

            next_heading = re.match(r"^#{1,6}\s+", text)
            if next_heading:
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

    def record(name, item, evidence_text=None):
        normalized = str(name or "").strip().lower()
        if not normalized or len(normalized) > 160:
            return
        entry = grouped.setdefault(normalized, {
            "name": normalized,
            "evidence": [],
            "sources": [],
            "status": "mentioned_not_verified",
        })
        evidence = {
            "text": (evidence_text or item["text"])[:1000],
            "source": item["source"],
            "line": item["line"],
        }
        if evidence not in entry["evidence"]:
            entry["evidence"].append(evidence)
        if item["source"] not in entry["sources"]:
            entry["sources"].append(item["source"])

    by_source = {}
    for item in lines:
        by_source.setdefault(item["source"], []).append(item)

    for source, source_lines in by_source.items():
        filename = source.replace("\\", "/").rsplit("/", 1)[-1].lower()
        for item in source_lines:
            for name, pattern in DEPENDENCY_PATTERNS:
                if re.search(pattern, item["text"], re.I):
                    record(name, item)

        if filename in {"requirements.txt", "requirements-dev.txt"}:
            for item in source_lines:
                value = item["text"].strip()
                if not value or value.startswith(("#", "-", "--")):
                    continue
                match = re.match(
                    r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^]]+\])?\s*(?:[<>=!~;\[]|$)",
                    value,
                )
                if match:
                    record(match.group(1), item, "Dependency declaration: " + value)

        elif filename == "package.json":
            raw = "\n".join(item["text"] for item in source_lines)
            try:
                manifest = json.loads(raw)
            except (ValueError, TypeError):
                manifest = {}
            if isinstance(manifest, dict):
                for section in (
                    "dependencies", "devDependencies",
                    "optionalDependencies", "peerDependencies",
                ):
                    values = manifest.get(section, {})
                    if isinstance(values, dict):
                        for name in values:
                            first = source_lines[0] if source_lines else None
                            if first:
                                record(name, first, f"{section} dependency: {name}")

        elif filename in {"pyproject.toml", "cargo.toml"}:
            in_dependency_section = False
            for item in source_lines:
                value = item["text"].strip()
                section = re.match(r"^\[([^]]+)\]$", value)
                if section:
                    in_dependency_section = (
                        section.group(1).lower().endswith("dependencies")
                        or section.group(1).lower() == "project.optional-dependencies"
                    )
                    continue
                if not in_dependency_section:
                    continue
                if filename == "pyproject.toml":
                    package = re.match(r"""^["']?([A-Za-z0-9][A-Za-z0-9_.-]*)["']?\s*(?:[<>=!~;\[]|$)""", value)
                else:
                    package = re.match(r"""^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*=""", value)
                if package:
                    record(package.group(1), item, "Manifest dependency: " + value)

        elif filename == "go.mod":
            in_require = False
            for item in source_lines:
                value = item["text"].strip()
                if value.startswith("require ("):
                    in_require = True
                    continue
                if in_require and value == ")":
                    in_require = False
                    continue
                if value.startswith("require "):
                    parts = value.split()
                    if len(parts) >= 2:
                        record(parts[1], item, "Go module dependency: " + value)
                elif in_require:
                    parts = value.split()
                    if len(parts) >= 2 and not value.startswith("//"):
                        record(parts[0], item, "Go module dependency: " + value)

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

    current_source = None
    for item in skill_lines:
        if item["source"] != current_source:
            current_source = item["source"]
            section_level = None
            section_kind = None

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
    prompt_pattern = re.compile(r"^(?:\\$|>|PS>)\\s+(.+)$", re.I)
    for item in skill_lines:
        text = item["text"]
        prompted = prompt_pattern.match(text)
        if prompted:
            candidate = prompted.group(1).strip().strip("`")
        elif COMMAND_PATTERN.match(text):
            candidate = text.strip().strip("`")
        else:
            continue
        if not candidate:
            continue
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

    # Analyze the complete set of successfully read text documents, not
    # SKILL.md alone. Referenced docs often contain the actual I/O contract,
    # stage details, commands, approval gates, and quality criteria.
    documentation_lines = all_lines

    labeled = []
    for item in documentation_lines:
        labeled.extend(_extract_labeled(
            item["text"], item["source"], item["line"]
        ))

    labeled.extend(_extract_section_labeled(documentation_lines))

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

    for item in documentation_lines:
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

    warnings = []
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

    stages = _extract_stages(documentation_lines)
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
            item for item in documentation_lines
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
        "commands": _extract_commands(documentation_lines),
        "user_gates": gates,
        "quality_checks": quality_checks,
        "file_count": data.get("file_count", len(files)),
        "truncated": bool(data.get("truncated")),
        "reader_errors": data.get("errors", []),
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
