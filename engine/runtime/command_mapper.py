"""Conservative command classification and stage association.

This module only analyzes command text and documentation. It never executes code.
Commands that look like validation, testing, installation, or setup are never
eligible for production execution.
"""
import re

VALIDATION = re.compile(
    r"(?i)(?:^|[\s/_-])(?:test|tests|unittest|pytest|validate|validation|"
    r"verify|verification|check|lint|preview|dry[-_ ]?run)(?:$|[\s./_-])"
)
INSTALL = re.compile(
    r"(?i)(?:\bpip(?:3)?\s+install\b|\bnpm\s+install\b|"
    r"\bnpx\b.*\binstall\b|\bapt(?:-get)?\s+install\b|"
    r"\bpkg\s+install\b|\bconda\s+install\b)"
)
SETUP = re.compile(
    r"(?i)(?:\bsetup\b|\binitialize\b|\bbootstrap\b|"
    r"\bconfigure\b|\bcreate\s+(?:the\s+)?environment\b)"
)

def _line_number(value):
    try:
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None

def classify_and_map_commands(analysis):
    commands = analysis.get("commands", []) if isinstance(analysis, dict) else []
    docs = analysis.get("stage_documentation", []) if isinstance(analysis, dict) else []
    stages = analysis.get("stages", []) if isinstance(analysis, dict) else []
    if not isinstance(commands, list):
        commands = []
    if not isinstance(docs, list):
        docs = []
    if not isinstance(stages, list):
        stages = []

    mapped = []
    for item in commands[:30]:
        if not isinstance(item, dict):
            continue
        command = item.get("command")
        if not isinstance(command, str) or not command.strip():
            continue
        source = item.get("source")
        line = _line_number(item.get("line"))
        stage_match = None
        for index, doc in enumerate(docs[:100]):
            if not isinstance(doc, dict) or doc.get("source") != source:
                continue
            start = _line_number(doc.get("line"))
            text = doc.get("text", "")
            if start is None or not isinstance(text, str):
                continue
            explicit_end = _line_number(doc.get("end_line"))
            later_starts = [
                _line_number(other.get("line"))
                for other in docs
                if isinstance(other, dict)
                and other.get("source") == source
                and _line_number(other.get("line")) is not None
                and _line_number(other.get("line")) > start
            ]
            inferred_end = min(later_starts) - 1 if later_starts else None
            end = min(
                value for value in (explicit_end, inferred_end)
                if value is not None
            ) if explicit_end is not None or inferred_end is not None else start
            if line is not None and start <= line <= end:
                stage_match = {
                    "stage_id": f"stage_{index + 1:03d}",
                    "stage_title": str(doc.get("title", ""))[:300],
                    "evidence": "Command source line falls inside this documented stage.",
                    "stage_text": text[:1000],
                }
                break

        if INSTALL.search(command):
            category = "installation"
            eligible = False
            reason = "Installation commands require a separate explicit setup workflow."
        elif (
            VALIDATION.search(command)
            and not (
                re.search(r"(?i)(?:^|\\s)(?:--preview|preview)(?:$|\\s)", command)
                and stage_match
                and re.search(
                    r"(?i)\\bpreview\\b|معاينة",
                    str(stage_match.get("stage_title", "")) + " " +
                    str(stage_match.get("stage_text", "")),
                )
            )
        ):
            category = "validation"
            eligible = False
            reason = "Validation or test commands are review-only, not production steps."
        elif SETUP.search(command):
            category = "setup"
            eligible = False
            reason = "Environment setup commands are not production execution."
        elif stage_match:
            category = "production_candidate"
            eligible = True
            reason = "Command is documented inside a stage; human review is still required."
        else:
            category = "unmapped"
            eligible = False
            reason = "No documented stage could be associated with this command."

        mapped.append({
            "command": command.strip(),
            "source": str(source or "")[:500],
            "line": line,
            "category": category,
            "stage_id": stage_match.get("stage_id") if stage_match else None,
            "stage_title": stage_match.get("stage_title") if stage_match else None,
            "mapping_evidence": stage_match.get("evidence") if stage_match else None,
            "classification_reason": reason,
            "eligible_for_execution": eligible,
            "requires_review": True,
            "executed": False,
        })
    return mapped
