from .stage_mapper import map_stage_io
from .stage_dependency_mapper import map_stage_dependencies
from .command_mapper import classify_and_map_commands
def build_execution_plan(
    analysis,
    environment,
    available_inputs=None,
    compatibility=None,
):
    available_inputs = available_inputs or []
    environment = environment if isinstance(environment, dict) else {}

    if not isinstance(analysis, dict) or not analysis.get("ok"):
        return {
            "ok": False,
            "status": "not_ready",
            "reasons": ["Skill analysis failed."],
            "execution_authorized": False,
            "executed_skill_code": False,
            "installed_anything": False,
        }

    if analysis.get("read_complete") is not True:
        reasons = ["Skill files were not read completely; execution planning is blocked."]
        incomplete_reasons = analysis.get("incomplete_reasons", [])
        if isinstance(incomplete_reasons, list) and incomplete_reasons:
            reasons.extend(str(item)[:300] for item in incomplete_reasons[:50])
        return {
            "ok": False,
            "status": "not_ready",
            "reasons": reasons,
            "read_complete": False,
            "execution_authorized": False,
            "executed_skill_code": False,
            "installed_anything": False,
        }

    dependencies = environment.get("dependencies", [])
    if not isinstance(dependencies, list):
        dependencies = []

    required_dependencies = [
        item for item in dependencies
        if isinstance(item, dict)
        and item.get("requirement") == "explicitly_required"
    ]
    optional_dependencies = [
        item for item in dependencies
        if isinstance(item, dict)
        and item.get("requirement") == "optional"
    ]
    unspecified_dependencies = [
        item for item in dependencies
        if isinstance(item, dict)
        and item.get("requirement", "unspecified") == "unspecified"
    ]

    missing = [
        item.get("name", "unknown")
        for item in required_dependencies
        if item.get("status") == "missing"
    ]

    failed = [
        item.get("name", "unknown")
        for item in required_dependencies
        if item.get("verification_status") == "failed"
        or (
            item.get("status") == "available"
            and item.get("operational") is False
        )
    ]

    unknown = [
        item.get("name", "unknown")
        for item in dependencies
        if isinstance(item, dict)
        and item.get("requirement") != "optional"
        and (
            item.get("status") == "unknown"
            or (
                item.get("status") == "available"
                and item.get("operational") is None
            )
        )
    ]

    unsupported = []
    compatibility_failed = []
    if isinstance(compatibility, dict):
        unsupported = [
            item.get("name", "unknown")
            for item in compatibility.get("unsupported_dependencies", [])
            if isinstance(item, dict)
            and item.get("requirement") == "explicitly_required"
        ]
        compatibility_failed = [
            item.get("name", "unknown")
            for item in compatibility.get("failed_dependencies", [])
            if isinstance(item, dict)
            and item.get("requirement") == "explicitly_required"
        ]
        failed = sorted(set(failed + compatibility_failed))

    required_inputs = analysis.get("inputs", [])
    supplied = {
        " ".join(str(item).lower().split())
        for item in available_inputs
        if str(item).strip()
    }
    input_results = []

    for item in required_inputs:
        if not isinstance(item, dict):
            continue

        value = str(item.get("value", ""))
        normalized = " ".join(value.lower().split())
        base_label = normalized.split("(", 1)[0].strip(" :-")

        matches = bool(base_label) and any(
            token == base_label
            or token.startswith(base_label + " ")
            or base_label.startswith(token + " ")
            for token in supplied
        )

        input_results.append({
            "value": value,
            "available": matches,
            "requirement": item.get("requirement", "unspecified"),
            "source": item.get("source"),
            "confidence": item.get("confidence"),
        })

    missing_inputs = [
        item["value"]
        for item in input_results
        if not item["available"]
        and item.get("requirement") == "required"
    ]

    stage_mapping = map_stage_io(analysis)
    stage_dependency_mapping = map_stage_dependencies(analysis)
    stages = analysis.get("stages", [])
    commands = classify_and_map_commands(analysis)
    reasons = []

    if missing:
        reasons.append("Missing dependencies: " + ", ".join(missing))

    if unknown:
        reasons.append("Unverified dependencies: " + ", ".join(unknown))

    if failed:
        reasons.append("Failed dependencies: " + ", ".join(failed))

    if unsupported:
        reasons.append(
            "Unsupported dependencies: " + ", ".join(unsupported)
        )

    if missing_inputs:
        reasons.append("Required inputs are not supplied.")

    compatibility_status = (
        compatibility.get("status")
        if isinstance(compatibility, dict)
        else "not_checked"
    )

    if compatibility_status == "incompatible":
        reasons.append("Skill compatibility check failed.")
    elif compatibility_status in ("partially_compatible", "unknown", "not_checked"):
        reasons.append(
            "Some platform or optional execution paths require verification."
        )

    hard_block = bool(
        missing
        or failed
        or unsupported
        or compatibility_status == "incompatible"
    )

    needs_review = bool(
        unknown
        or missing_inputs
        or compatibility_status in ("unknown", "not_checked")
    )

    if hard_block:
        status = "not_ready"
    elif needs_review:
        status = "partially_ready"
    else:
        status = "ready_for_review"

    return {
        "ok": True,
        "status": status,
        "skill": analysis.get("metadata", {}).get("name", "unknown"),
        "description": analysis.get("description", ""),
        "inputs": input_results,
        "outputs": analysis.get("outputs", []),
        "dependencies": dependencies,
        "required_dependencies": required_dependencies,
        "optional_dependencies": optional_dependencies,
        "unspecified_dependencies": unspecified_dependencies,
        "missing_dependencies": missing,
        "failed_dependencies": failed,
        "unsupported_dependencies": (
            compatibility.get("unsupported_dependencies", [])
            if isinstance(compatibility, dict)
            else []
        ),
        "compatibility_status": compatibility_status,
        "stages": stages,
        "stage_documentation": analysis.get("stage_documentation", []),
        "stage_mapping": stage_mapping,
        "stage_dependency_mapping": stage_dependency_mapping,
        "commands": commands,
        "command_classification": {
            "total": len(commands),
            "production_candidates": sum(1 for item in commands if item["category"] == "production_candidate"),
            "validation": sum(1 for item in commands if item["category"] == "validation"),
            "installation": sum(1 for item in commands if item["category"] == "installation"),
            "setup": sum(1 for item in commands if item["category"] == "setup"),
            "unmapped": sum(1 for item in commands if item["category"] == "unmapped"),
            "human_review_required": True,
            "execution_authorized": False,
        },
        "user_gates": analysis.get("user_gates", []),
        "quality_checks": analysis.get("quality_checks", []),
        "warnings": analysis.get("warnings", []),
        "reasons": reasons,
        "execution_authorized": False,
        "executed_skill_code": False,
        "installed_anything": False,
    }
