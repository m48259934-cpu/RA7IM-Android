"""Conservative, documentation-based stage dependency mapping.

This module only analyzes documentation. It never executes skill code.
Stage order alone is not treated as a dependency.
"""

import re


MAX_STAGES = 100
MAX_DOCS_PER_STAGE = 40
MAX_DOC_TEXT = 5000

PATH_PATTERN = re.compile(
    r"(?<![\w.-])(?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,12}(?![\w.-])"
)

PRODUCED_PATH_PATTERN = re.compile(
    r"\b(?:write|writes|wrote|create|creates|created|generate|generates|"
    r"generated|produce|produces|save|saves|saved|export|exports|output)\b"
    r"\s+(?:the\s+)?[`\"]?"
    r"((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,12})",
    re.I,
)

DIRECT_DEPENDENCY_PATTERNS = [
    re.compile(
        r"\b(?:after|following|depends\s+on|requires|once)\s+"
        r"(?:the\s+)?(?:stage|step)\s*#?(\d+)\b",
        re.I,
    ),
    re.compile(
        r"(?:بعد|عقب|يعتمد\s+على|يتطلب)\s+"
        r"(?:المرحلة|مرحلة|الخطوة|خطوة)\s*#?(\d+)",
        re.I,
    ),
]


def _safe_stages(analysis):
    stages = analysis.get("stages", [])
    if not isinstance(stages, list):
        return []
    return [
        item for item in stages[:MAX_STAGES]
        if isinstance(item, dict)
        and isinstance(item.get("title"), str)
        and item["title"].strip()
    ]


def _safe_docs(analysis, stages):
    docs = analysis.get("stage_documentation", [])
    if not isinstance(docs, list):
        docs = []

    result = []
    for index, stage in enumerate(stages):
        stage_id = f"stage_{index + 1:03d}"
        matching = next(
            (
                item for item in docs
                if isinstance(item, dict)
                and item.get("stage_id") == stage_id
            ),
            {},
        )
        text = matching.get("text", "")
        if not isinstance(text, str):
            text = ""
        result.append({
            "stage_id": stage_id,
            "title": stage["title"][:300],
            "source": str(matching.get("source", stage.get("source", "")))[:500],
            "line": matching.get("line", stage.get("line")),
            "text": text[:MAX_DOC_TEXT],
        })
    return result


def _stage_number(title):
    match = re.match(r"^\s*(\d+)\s*[\).:\-]?", title)
    return int(match.group(1)) if match else None


def _paths(text):
    return set(PATH_PATTERN.findall(text or ""))


def _find_cycles(stage_ids, edges):
    graph = {stage_id: [] for stage_id in stage_ids}
    for edge in edges:
        graph.setdefault(edge["from_stage"], []).append(edge["to_stage"])

    visiting = set()
    visited = set()
    cycles = []

    def visit(node, trail):
        if node in visiting:
            start = trail.index(node) if node in trail else 0
            cycles.append(trail[start:] + [node])
            return
        if node in visited:
            return

        visiting.add(node)
        trail.append(node)
        for neighbor in graph.get(node, []):
            visit(neighbor, trail)
        trail.pop()
        visiting.remove(node)
        visited.add(node)

    for stage_id in stage_ids:
        if stage_id not in visited:
            visit(stage_id, [])

    return cycles


def _empty_result(status):
    return {
        "status": status,
        "stages": [],
        "dependencies": [],
        "cycles": [],
        "statistics": {
            "stage_count": 0,
            "dependency_count": 0,
            "explicit_stage_references": 0,
            "explicit_artifact_references": 0,
        },
        "sequence": [],
        "sequence_is_not_dependency": True,
        "human_review_required": True,
        "execution_authorized": False,
        "executed_skill_code": False,
        "commands_executed": False,
        "installed_anything": False,
    }


def map_stage_dependencies(analysis):
    """Map only dependencies supported by explicit documentation evidence."""
    if not isinstance(analysis, dict) or not analysis.get("ok"):
        return _empty_result("invalid_analysis")

    stages = _safe_stages(analysis)
    docs = _safe_docs(analysis, stages)

    if not stages:
        return _empty_result("needs_stage_definition")

    stage_numbers = {}
    for doc in docs:
        number = _stage_number(doc["title"])
        if number is not None:
            stage_numbers[number] = doc["stage_id"]

    edges = []
    seen = set()

    def add_edge(source_doc, target_id, evidence_type, evidence_text):
        source_id = source_doc["stage_id"]
        if source_id == target_id:
            return
        key = (source_id, target_id, evidence_type)
        if key in seen:
            return
        seen.add(key)
        edges.append({
            "from_stage": target_id,
            "to_stage": source_id,
            "type": evidence_type,
            "confidence": "explicit",
            "evidence": evidence_text[:500],
            "source": source_doc["source"],
            "line": source_doc["line"],
            "requires_review": True,
        })

    # Explicit references such as "after stage 2" or "depends on step 1".
    for doc in docs:
        for line in doc["text"].splitlines():
            for pattern in DIRECT_DEPENDENCY_PATTERNS:
                for match in pattern.finditer(line):
                    referenced_number = int(match.group(1))
                    referenced_id = stage_numbers.get(referenced_number)
                    if referenced_id:
                        add_edge(
                            doc,
                            referenced_id,
                            "explicit_stage_reference",
                            line.strip(),
                        )

    # Artifact flow: one stage documents producing a path another stage uses.
    produced_by = {}
    for doc in docs:
        for line in doc["text"].splitlines():
            for match in PRODUCED_PATH_PATTERN.finditer(line):
                path = match.group(1)
                produced_by.setdefault(path, set()).add(doc["stage_id"])

    for consumer in docs:
        referenced_paths = _paths(consumer["text"])
        for path in referenced_paths:
            for producer_id in produced_by.get(path, set()):
                if producer_id != consumer["stage_id"]:
                    add_edge(
                        consumer,
                        producer_id,
                        "explicit_artifact_reference",
                        f"References artifact produced by another stage: {path}",
                    )

    # Explicit preview gate: the documentation forbids full rendering
    # until the preview stage has passed.
    for index, doc in enumerate(docs):
        for line in doc["text"].splitlines():
            normalized = line.strip().lower()
            if re.search(
                r"do not run the full render before this passes",
                normalized,
            ):
                render_doc = next(
                    (
                        item for item in docs
                        if "render" in item["title"].lower()
                    ),
                    None,
                )
                if render_doc:
                    add_edge(
                        render_doc,
                        doc["stage_id"],
                        "explicit_prerequisite_gate",
                        line.strip(),
                    )

    stage_ids = [doc["stage_id"] for doc in docs]
    cycles = _find_cycles(stage_ids, edges)

    stage_results = []
    for doc in docs:
        incoming = [
            edge for edge in edges
            if edge["to_stage"] == doc["stage_id"]
        ]
        outgoing = [
            edge for edge in edges
            if edge["from_stage"] == doc["stage_id"]
        ]
        stage_results.append({
            "stage_id": doc["stage_id"],
            "title": doc["title"],
            "depends_on": [edge["from_stage"] for edge in incoming],
            "unlocks": [edge["to_stage"] for edge in outgoing],
            "mapping_status": "explicitly_mapped" if incoming else "no_explicit_dependency_found",
            "requires_review": True,
        })

    if cycles:
        status = "dependency_cycle_detected"
    elif edges:
        status = "explicit_dependencies_found"
    else:
        status = "no_explicit_dependencies_found"

    return {
        "status": status,
        "stages": stage_results,
        "dependencies": edges,
        "cycles": cycles,
        "statistics": {
            "stage_count": len(stages),
            "dependency_count": len(edges),
            "explicit_stage_references": sum(
                edge["type"] == "explicit_stage_reference" for edge in edges
            ),
            "explicit_artifact_references": sum(
                edge["type"] == "explicit_artifact_reference" for edge in edges
            ),
        },
        "sequence": stage_ids,
        "sequence_is_not_dependency": True,
        "human_review_required": True,
        "execution_authorized": False,
        "executed_skill_code": False,
        "commands_executed": False,
        "installed_anything": False,
    }
