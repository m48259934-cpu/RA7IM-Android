"""Evidence-based skill analyzer. Never executes skill instructions."""
import re
import json

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

try:
    import yaml
except ImportError:
    yaml = None

try:
    from .skill_reader import read_skill
except ImportError:
    from skill_reader import read_skill


DEPENDENCY_PATTERNS = [
    ("ffmpeg", r"\bffmpeg\b"),
    ("ffprobe", r"\bffprobe\b"),
    ("cairosvg", r"\bcairosvg\b"),
    ("pillow", r"\bpillow\b"),
    ("python", r"\bpython(?:3)?\b"),
    ("pip", r"\bpip(?:3)?\s+install\b"),
    ("numpy", r"\bnumpy\b"),
    ("playwright", r"\bplaywright\b"),
    ("chromium", r"\bchromium\b"),
    ("faster-whisper", r"\bfaster[-_]whisper\b"),
    ("fonts-noto-core", r"\bfonts-noto-core\b"),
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
    r"(input|inputs|required input|user input|optional input|optional inputs|"
    r"output|outputs|result|deliverable|livrable|livrables|"
    r"المدخلات|المدخل|المخرجات|المخرج|النتيجة|"
    r"entradas|entrada|entrées|entrée|entrees|entree|eingaben|eingabe|"
    r"salidas|salida|entrées|entrée|entrees|entree|sorties|sortie|ausgaben|ausgabe)"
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
    r"|(?:اسأل المستخدم|انتظر تأكيد المستخدم|انتظر موافقة المستخدم|"
    r"انتظر الموافقة|انتظر اختياره|انتظر اختيار المستخدم|لا تكمل بدونه|بموافقة المستخدم)",
    re.I,
)

QUALITY_PATTERN = re.compile(
    r"\b(?:must pass|must be verified|"
    r"must be checked|must meet|"
    r"ensure that|verify that|"
    r"do not proceed unless|"
    r"quality bar|acceptance criteria)\b"
    r"|(?:يجب اجتياز|يجب التحقق|"
    r"معايير القبول|لا تنتقل قبل|افتح الصورة|انظر إليها|تأكد من)",
    re.I,
)

COMMAND_PATTERN = re.compile(
    r"^\s*(?:\$|>)?\s*"
    r"(?:python(?:3)?|pip(?:3)?|ffmpeg|playwright|"
    r"npm|npx|node|git|docker|blender|cargo|rustc)\b",
    re.I,
)


def _frontmatter(text):
    if not isinstance(text, str) or not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    if yaml is not None:
        try:
            parsed = yaml.safe_load(parts[1])
            if isinstance(parsed, dict):
                return {str(key).lower(): value for key, value in parsed.items()}
        except (ValueError, TypeError):
            pass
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



# Structured skill metadata uses a deliberately small, safe data-only parser.
# YAML is loaded with safe_load; no constructors, imports, or skill code run.
INPUT_KEYS = {
    "input", "inputs", "required_input", "required_inputs", "optional_input", "optional_inputs",
    "optional_input", "optional_inputs", "user_input", "user_inputs",
    "parameters", "parametres", "parametros", "entradas", "entrada", "entrées", "entrée",
    "entrees", "entree", "eingaben", "eingabe",
    "المدخل", "المدخلات", "مدخلات", "مدخل",
}
OUTPUT_KEYS = {
    "output", "outputs", "deliverable", "deliverables",
    "artifact", "artifacts", "result", "results", "livrable", "livrables",
    "salida", "salidas", "sortie", "sorties", "livrable", "livrables",
    "ausgabe", "ausgaben", "مخرج", "المخرج", "المخرجات",
    "الناتج", "النواتج", "النتيجة",
}
STAGE_KEYS = {
    "workflow", "pipeline", "stages", "stage", "steps", "step",
    "phases", "phase", "process", "procedure", "etapas",
    "pasos", "etape", "etapes", "schritte", "ablauf",
    "سير العمل", "المراحل", "مرحلة", "الخطوات", "خطوات العمل",
}
STRUCTURED_SUFFIXES = {".json", ".yaml", ".yml", ".toml"}


def _normalized_key(value):
    value = str(value or "").strip().lower()
    value = re.sub(r"[\s-]+", "_", value)
    return value


def _structured_document(file):
    path = str(file.get("path", ""))
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    content = file.get("content", "")
    if not isinstance(content, str):
        return None
    try:
        if suffix == ".json":
            return json.loads(content)
        if suffix == ".toml" and tomllib is not None:
            return tomllib.loads(content)
        if suffix in {".yaml", ".yml"} and yaml is not None:
            return yaml.safe_load(content)
    except Exception:
        return None
    return None


def _walk_named_values(value, aliases, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = _normalized_key(key)
            if normalized in aliases:
                yield normalized, child, path + (str(key),)
            yield from _walk_named_values(child, aliases, path + (str(key),))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_named_values(child, aliases, path + (str(index),))


def _structured_item_text(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, (int, float, bool)):
        return str(item)
    if not isinstance(item, dict):
        return ""
    name = next((
        item.get(key) for key in
        ("name", "title", "label", "id", "key", "path", "filename")
        if isinstance(item.get(key), (str, int, float))
        and str(item.get(key)).strip()
    ), None)
    description = next((
        item.get(key) for key in
        ("description", "details", "purpose", "format", "type")
        if isinstance(item.get(key), str) and item.get(key).strip()
    ), None)
    if name is not None and description and str(name) != description:
        return f"{name} — {description}"
    if name is not None:
        return str(name).strip()
    if description:
        return description.strip()
    return json.dumps(item, ensure_ascii=False, sort_keys=True)[:1000]


def _structured_items(value):
    if isinstance(value, dict):
        # A mapping such as {brand_logo: optional, narration: required}.
        if any(key in value for key in (
            "name", "title", "label", "id", "description", "details",
            "path", "filename", "type", "format",
        )):
            return [value]
        return [
            {"name": key, "description": child}
            if isinstance(child, str) else {"name": key, **(child if isinstance(child, dict) else {})}
            for key, child in value.items()
        ]
    if isinstance(value, list):
        return value
    return [value]


def _extract_structured_io_and_stages(files):
    labeled = []
    stages = []
    for file in files:
        if file.get("kind") != "text":
            continue
        path = str(file.get("path", ""))
        suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
        document = _structured_document(file) if suffix in STRUCTURED_SUFFIXES else None
        if document is None:
            continue

        for direction, aliases in (("input", INPUT_KEYS), ("output", OUTPUT_KEYS)):
            for key, raw_value, key_path in _walk_named_values(document, aliases):
                for raw_item in _structured_items(raw_value):
                    value = _structured_item_text(raw_item)
                    if not value:
                        continue
                    requirement = "unspecified"
                    if isinstance(raw_item, dict):
                        if raw_item.get("required") is True or raw_item.get("mandatory") is True:
                            requirement = "required"
                        elif raw_item.get("required") is False or raw_item.get("optional") is True:
                            requirement = "optional"
                    labeled.append({
                        "value": value[:1000],
                        "source": path,
                        "line": 1,
                        "confidence": "structured_metadata",
                        "type": direction,
                        "requirement": requirement,
                        "metadata_path": ".".join(key_path)[:500],
                    })

        for key, raw_value, key_path in _walk_named_values(document, STAGE_KEYS):
            candidates = raw_value if isinstance(raw_value, list) else (
                list(raw_value.values()) if isinstance(raw_value, dict)
                and not any(field in raw_value for field in ("name", "title", "label", "id", "description", "action"))
                else [raw_value]
            )
            for candidate in candidates:
                title = _structured_item_text(candidate)
                if not title:
                    continue
                stages.append({
                    "title": title[:300],
                    "source": path,
                    "line": 1,
                    "confidence": "structured_metadata",
                    "metadata_path": ".".join(key_path)[:500],
                })

    return labeled, stages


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

        normalized_label = _normalized_key(label)
        is_input = normalized_label in INPUT_KEYS
        record = {
            "value": value,
            "source": source,
            "line": line,
            "confidence": "explicit",
            "type": "input" if is_input else "output",
        }
        if is_input:
            if normalized_label.startswith("required_"):
                record["requirement"] = "required"
            elif normalized_label.startswith("optional_"):
                record["requirement"] = "optional"
        found.append(record)

    return found


def _extract_section_labeled(skill_lines):
    found = []
    section_pattern = re.compile(
        r"^(?:#{1,6}\s+)?"
        r"(input|inputs|required input|user input|optional input|optional inputs|"
        r"output|outputs|result|deliverable|"
        r"entradas|entrada|entrées|entrée|entrees|entree|eingaben|eingabe|"
        r"salidas|salida|sorties|sortie|ausgaben|ausgabe|livrable|livrables|"
        r"المدخلات|المدخل|المخرجات|المخرج|النتيجة)"
        r"\s*[:：]?\s*$",
        re.I,
    )
    list_pattern = re.compile(
        r"^\s*(?:[-*+•]\s+|\d+[.)]\s+)(.+?)\s*$"
    )

    for index, item in enumerate(skill_lines):
        heading = section_pattern.match(item["text"].strip())
        if not heading:
            continue

        label = heading.group(1).lower()
        is_input = _normalized_key(label) in INPUT_KEYS

        for following in skill_lines[index + 1:]:
            # A section belongs to its source document only; never absorb
            # list items from the next referenced file.
            if following["source"] != item["source"]:
                break

            text = following["text"].strip()

            next_heading = (
                re.match(r"^#{1,6}\s+", text)
                or section_pattern.match(text)
                or re.match(
                    r"^[A-Za-zÀ-ÿ\u0600-\u06FF][^:：]{1,80}[:：]\s*$",
                    text,
                )
            )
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
            normalized_label = _normalized_key(label)
            if is_input:
                if normalized_label.startswith("required_"):
                    requirement = "required"
                elif normalized_label.startswith("optional_"):
                    requirement = "optional"
                elif re.search(r"\b(?:optional|opcional|facultatif|facultative|freiwillig)\b", value, re.I):
                    requirement = "optional"
                elif re.search(r"\b(?:preferred|recommended|recommande|recommandé)\b", value, re.I):
                    requirement = "recommended"
                elif re.search(r"\b(?:required|must|obligatoire|obligatorio|erforderlich)\b", value, re.I):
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
        ("workflow", r"^(?:workflow|work flow|flujo de trabajo|flux de travail|arbeitsablauf|سير العمل)(?:\s|$|[:：])"),
        ("pipeline", r"^(?:pipeline|process|procedure|proceso|procédure|ablauf|خط الإنتاج|مسار العمل)(?:\s|$|[:：])"),
        ("stages", r"^(?:stages?|phases?|etapas|étapes|phasen|المراحل|مرحلة)(?:\s|$|[:：])"),
        ("steps", r"^(?:steps?|pasos|etapes|schritte|الخطوات|خطوات العمل)(?:\s|$|[:：])"),
    ]

    markdown_heading_pattern = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
    plain_section_heading_pattern = re.compile(r"^()(.{2,80}?)\s*[:：]\s*$")
    numbered_heading = re.compile(
        r"^(?:\d+[\).:]?\s+|step\s+\d+\b|phase\s+\d+\b|"
        r"étape\s+\d+\b|etape\s+\d+\b|paso\s+\d+\b|etapa\s+\d+\b|schritt\s+\d+\b|stage\s+\d+\b|"
        r"مرحلة\s*\d+\b|خطوة\s*\d+\b)",
        re.I,
    )
    numbered_list = re.compile(r"^\s*(?:\d+[.)]\s+|[-*+]\s+)(.+?)\s*$")

    current_source = None
    for index, item in enumerate(skill_lines):
        if item["source"] != current_source:
            current_source = item["source"]
            section_level = None
            section_kind = None

        text = item["text"].strip()
        if re.match(
            r"^(?:step|stage|phase|étape|etape|paso|etapa|schritt|مرحلة|خطوة)\s+\d+\b",
            text, re.I
        ):
            stages.append({
                "title": text,
                "source": item["source"],
                "line": item["line"],
                "confidence": "numbered_stage_detected",
            })
            continue

        heading = markdown_heading_pattern.match(text)
        if heading is None and not re.match(r"^\d+[.)]\s+", text):
            heading = plain_section_heading_pattern.match(text)
        if heading is None:
            for kind, pattern in section_patterns:
                if re.match(pattern, text, re.I):
                    heading = re.match(r"^()(.+)$", text)
                    break
        if heading is None and index + 1 < len(skill_lines):
            following = skill_lines[index + 1]
            if (
                following["source"] == item["source"]
                and re.fullmatch(r"[-=~^]{3,}", following["text"].strip())
            ):
                heading = re.match(r"^()(.+)$", text)

        if heading:
            level = len(heading.group(1) or "")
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

            if numbered_heading.match(title) and (
                section_kind or re.match(
                    r"^(?:step|stage|phase|étape|etape|paso|etapa|schritt|مرحلة|خطوة)\b",
                    title, re.I
                )
            ):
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
    seen_commands = set()
    prompt_pattern = re.compile(r"^(?:\$|>|PS>)\s+(.+)$", re.I)

    for item in skill_lines:
        text = item["text"]
        candidates = []

        # Skill authors commonly put commands inline after a stage description.
        # Read only inline-code spans that begin with a recognized executable;
        # prose examples and ordinary file paths remain documentation.
        for match in re.finditer(r"`([^`]+)`", text):
            candidate = match.group(1).strip()
            if COMMAND_PATTERN.match(candidate):
                candidates.append(candidate)

        prompted = prompt_pattern.match(text)
        if prompted:
            candidate = prompted.group(1).strip().strip("`")
            if candidate:
                candidates.append(candidate)
        elif COMMAND_PATTERN.match(text):
            candidate = text.strip().strip("`")
            if candidate:
                candidates.append(candidate)

        for candidate in candidates:
            normalized = candidate.strip()
            if not normalized or normalized in seen_commands:
                continue
            seen_commands.add(normalized)
            commands.append({
                "command": normalized,
                "source": item["source"],
                "line": item["line"],
                "executed": False,
                "requires_review": True,
            })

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
    # SKILL.md alone. Invalid structured files are excluded from prose parsing
    # so malformed YAML/JSON cannot leak partial key/value fragments.
    invalid_structured_sources = set()
    for file in files:
        path = str(file.get("path", ""))
        suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
        if file.get("kind") == "text" and suffix in STRUCTURED_SUFFIXES:
            if _structured_document(file) is None:
                invalid_structured_sources.add(path)
    documentation_lines = [
        item for item in all_lines
        if item["source"] not in invalid_structured_sources
    ]

    labeled = []
    for item in documentation_lines:
        labeled.extend(_extract_labeled(
            item["text"], item["source"], item["line"]
        ))

    labeled.extend(_extract_section_labeled(documentation_lines))
    structured_labeled, structured_stages = _extract_structured_io_and_stages(files)
    labeled.extend(structured_labeled)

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

        declared_in_requirements = any(
            source.replace("\\", "/").rsplit("/", 1)[-1].lower()
            in {"requirements.txt", "requirements-dev.txt"}
            for source in dependency.get("sources", [])
        )
        runtime_evidence = (
            name == "ffmpeg"
            and re.search(
                r"(?i)(?:with|using|requires?)\s+ffmpeg\b|"
                r"ffmpeg\s+(?:only|required)|مع\s*ffmpeg|ffmpeg\s+فقط",
                evidence_text,
            )
        ) or (
            name == "chromium"
            and re.search(
                r"(?i)playwright.{0,40}chromium|chromium.{0,40}(?:launch|browser)",
                evidence_text,
            )
        )

        if optional_pattern.search(evidence_text) or name == "fonts-noto-core":
            requirement = "optional"
        elif required_pattern.search(evidence_text) or declared_in_requirements or runtime_evidence:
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
    if invalid_structured_sources:
        warnings.append("Some structured skill documents could not be parsed safely.")
    if not inputs:
        warnings.append("No explicit input declaration was detected.")
    if not outputs:
        warnings.append("No explicit output declaration was detected.")
    if not dependencies:
        warnings.append(
            "No known software dependency was detected; this does not prove none are required."
        )

    stages = _extract_stages(documentation_lines)
    stages.extend(structured_stages)
    unique_stages = []
    seen_stages = set()
    for stage in stages:
        key = (
            str(stage.get("source", "")),
            str(stage.get("title", "")).strip().casefold(),
        )
        if key not in seen_stages:
            seen_stages.add(key)
            unique_stages.append(stage)
    stages = unique_stages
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
