"""Conservative evidence-based input/output to stage mapping."""

import re
import unicodedata


MAX_ITEMS = 100
MAX_TEXT = 1000


INPUT_ACTIONS = {
    "read", "reading", "transcribe", "transcription",
    "inspect", "analyze", "analysis", "process",
    "plan", "extract", "parse",
    "قراءة", "اقرأ", "تفريغ", "حلل", "تحليل",
    "فحص", "معالجة", "استخراج",
    "lire", "lecture", "analyser", "analyser", "verifier", "vérifier", "extraire", "traiter",
    "leer", "lectura", "analizar", "revisar", "validar", "extraer", "procesar",
    "lesen", "prufen", "prüfen", "analysieren", "extrahieren", "verarbeiten",
}

OUTPUT_ACTIONS = {
    "produce", "create", "generate", "render",
    "export", "deliver", "write", "summarize",
    "summarise", "build", "publish", "encode",
    "إنشاء", "إنتاج", "أنشئ", "إنتاج", "تصيير",
    "تصدير", "تسليم", "اكتب", "لخص", "تلخيص",
    "creer", "créer", "generer", "générer", "produire", "rediger", "rédiger", "exporter",
    "crear", "generar", "producir", "redactar", "exportar",
    "erstellen", "erzeugen", "schreiben", "exportieren",
}

CONCEPTS = {
    "audio": {
        "audio", "narration", "voice", "recording", "sound",
        "صوت", "الصوت", "صوتي", "التسجيل",
    },
    "transcription": {
        "transcribe", "transcription", "speech", "speech-to-text",
        "transcript", "تفريغ", "التفريغ", "تحويل الكلام",
    },
    "text": {
        "text", "message", "written", "transcript", "script",
        "نص", "النص", "رسالة", "الكلام",
    },
    "reading": {
        "read", "reading", "inspect", "analyze", "analysis",
        "قراءة", "اقرأ", "فحص", "تحليل",
    },
    "summary": {
        "summary", "summarize", "summarise", "summarization",
        "ملخص", "تلخيص", "اختصار",
    },
    "video": {
        "video", "mp4", "movie", "film", "فيديو", "مرئي",
    },
    "rendering": {
        "render", "rendering", "export", "encode",
        "تصيير", "إخراج", "تصدير", "ترميز",
    },
    "delivery": {
        "deliver", "delivery", "final", "publish", "download",
        "deliverable", "تسليم", "نهائي", "الناتج", "التسليم",
    },
    "scene": {
        "scene", "scenes", "shot", "shots", "مشهد", "مشاهد",
    },
}

ALIASES = {
    "audio": {"transcription"},
    "transcription": {"audio", "text"},
    "text": {"reading", "transcription"},
    "reading": {"text"},
    "summary": {"text"},
    "video": {"rendering", "delivery"},
    "rendering": {"video", "delivery"},
    "delivery": {"video", "rendering"},
    "scene": {"video", "rendering"},
}


def _normalize(value):
    if not isinstance(value, str):
        return ""

    value = unicodedata.normalize("NFKC", value).lower()
    value = re.sub(r"[^\w\s-]", " ", value)
    return " ".join(value.split())


def _concepts(value):
    normalized = _normalize(value)
    if not normalized:
        return set()

    words = set(normalized.split())
    result = set()

    for concept, terms in CONCEPTS.items():
        for term in terms:
            term_normalized = _normalize(term)
            if not term_normalized:
                continue

            if " " in term_normalized:
                if term_normalized in normalized:
                    result.add(concept)
                    break
            elif term_normalized in words:
                result.add(concept)
                break

    expanded = set(result)
    for concept in result:
        expanded.update(ALIASES.get(concept, set()))

    return expanded


def _safe_items(value):
    if not isinstance(value, list):
        return []
    return [
        item for item in value[:MAX_ITEMS]
        if isinstance(item, dict)
        and isinstance(item.get("value"), str)
        and item["value"].strip()
        and len(item["value"]) <= MAX_TEXT
    ]


def _safe_stages(value):
    if not isinstance(value, list):
        return []

    result = []
    for item in value[:MAX_ITEMS]:
        if not isinstance(item, dict):
            continue

        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        if len(title) > MAX_TEXT:
            continue

        result.append(item)

    return result



LEXICAL_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "for", "with", "from",
    "in", "on", "at", "by", "is", "are", "be", "as", "that", "this",
    "user", "input", "inputs", "output", "outputs", "final", "required",
    "optional", "file", "files", "item", "items", "data", "result",
    "de", "la", "le", "les", "des", "du", "et", "pour", "avec", "dans",
    "el", "la", "los", "las", "del", "y", "para", "con", "en",
    "der", "die", "das", "und", "mit", "von", "zu", "im", "ein", "eine",
    "من", "في", "على", "إلى", "عن", "مع", "و", "أو", "ال", "ملف", "ملفات",
}


def _lexical_terms(value):
    words = set(_normalize(value).split())
    return {
        word for word in words
        if len(word) > 2 and word not in LEXICAL_STOPWORDS
        and not word.isdigit()
    }



def _match_item(item, stages, direction):
    item_text = item["value"]
    item_concepts = _concepts(item_text)

    allowed_actions = (
        INPUT_ACTIONS if direction == "input"
        else OUTPUT_ACTIONS
    )

    matches = []

    for index, stage in enumerate(stages, 1):
        title = stage["title"]
        normalized_title = _normalize(title)
        stage_words = set(normalized_title.split())

        # A stage must contain an action appropriate to the
        # direction of the relationship.
        action_hits = sorted(stage_words & allowed_actions)
        if not action_hits:
            continue

        stage_concepts = _concepts(title)

        # A final video artifact should not be mapped to
        # scene construction merely because its description
        # mentions scenes.
        item_words = set(_normalize(item_text).split())
        final_markers = {
            "finished", "final", "completed", "deliverable"
        }
        final_video_output = (
            direction == "output"
            and bool(item_words & final_markers)
            and bool(item_concepts & {"video", "rendering", "delivery"})
        )

        scene_build_stage = (
            "scene" in stage_concepts
            and bool(set(action_hits) & {"build", "create", "generate"})
        )

        if final_video_output and scene_build_stage:
            continue

        shared = sorted(item_concepts & stage_concepts)
        if not shared:
            # Generic domain vocabulary is not enumerable in advance.
            # A direction-compatible action plus a specific shared term
            # provides a conservative, review-only lexical association.
            lexical_overlap = (
                _lexical_terms(item_text)
                & _lexical_terms(title)
            )
            shared = [
                "term:" + token
                for token in sorted(lexical_overlap)
            ][:8]

        if not shared:
            continue

        matches.append({
            "stage_id": f"stage_{index:03d}",
            "stage_title": title,
            "confidence": "inferred",
            "evidence": {
                "item_value": item_text,
                "stage_title": title,
                "shared_concepts": shared,
                "action_evidence": action_hits,
                "source": item.get("source"),
                "line": item.get("line"),
                "stage_source": stage.get("source"),
                "stage_line": stage.get("line"),
            },
            "reason": (
                "The stage has a direction-compatible action and "
                "shares documented concepts with the item. "
                "Human review is still required."
            ),
            "requires_review": True,
        })

    return matches


def map_stage_io(analysis):
    """Map documented inputs and outputs to stages without execution."""

    if not isinstance(analysis, dict) or analysis.get("ok") is not True:
        return {
            "ok": False,
            "status": "invalid_analysis",
            "input_mappings": [],
            "output_mappings": [],
            "stages": [],
            "execution_authorized": False,
            "executed_skill_code": False,
        }

    inputs = _safe_items(analysis.get("inputs"))
    outputs = _safe_items(analysis.get("outputs"))
    raw_stages = _safe_stages(analysis.get("stages"))

    input_mappings = []
    for item in inputs:
        matches = _match_item(item, raw_stages, "input")
        input_mappings.append({
            "value": item["value"],
            "source": item.get("source"),
            "line": item.get("line"),
            "confidence": item.get("confidence"),
            "status": "inferred" if matches else "unmapped",
            "matches": matches,
            "requires_review": bool(matches),
        })

    output_mappings = []
    for item in outputs:
        matches = _match_item(item, raw_stages, "output")
        output_mappings.append({
            "value": item["value"],
            "source": item.get("source"),
            "line": item.get("line"),
            "confidence": item.get("confidence"),
            "status": "inferred" if matches else "unmapped",
            "matches": matches,
            "requires_review": bool(matches),
        })

    stage_results = []
    for index, stage in enumerate(raw_stages, 1):
        stage_id = f"stage_{index:03d}"

        input_links = [
            {
                "value": item["value"],
                "confidence": match["confidence"],
                "requires_review": True,
            }
            for item in input_mappings
            for match in item["matches"]
            if match["stage_id"] == stage_id
        ]

        output_links = [
            {
                "value": item["value"],
                "confidence": match["confidence"],
                "requires_review": True,
            }
            for item in output_mappings
            for match in item["matches"]
            if match["stage_id"] == stage_id
        ]

        stage_results.append({
            "stage_id": stage_id,
            "title": stage["title"],
            "input_links": input_links,
            "output_links": output_links,
            "mapping_status": (
                "inferred"
                if input_links or output_links
                else "unmapped"
            ),
            "requires_review": True,
        })

    mapped_inputs = sum(
        1 for item in input_mappings if item["matches"]
    )
    mapped_outputs = sum(
        1 for item in output_mappings if item["matches"]
    )

    if not raw_stages:
        status = "needs_stage_definition"
    elif mapped_inputs or mapped_outputs:
        status = "partially_mapped"
    else:
        status = "unmapped"

    return {
        "ok": True,
        "status": status,
        "input_mappings": input_mappings,
        "output_mappings": output_mappings,
        "stages": stage_results,
        "statistics": {
            "input_count": len(inputs),
            "output_count": len(outputs),
            "stage_count": len(raw_stages),
            "mapped_inputs": mapped_inputs,
            "mapped_outputs": mapped_outputs,
            "unmapped_inputs": len(inputs) - mapped_inputs,
            "unmapped_outputs": len(outputs) - mapped_outputs,
            "explicit_mappings": 0,
            "inferred_mappings": sum(
                len(item["matches"])
                for item in input_mappings + output_mappings
            ),
        },
        "mapping_policy": "conservative_concept_overlap",
        "human_review_required": True,
        "execution_authorized": False,
        "executed_skill_code": False,
        "commands_executed": False,
        "installed_anything": False,
    }
