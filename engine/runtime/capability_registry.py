"""
RA7IM internal capability registry.

Only capabilities defined by trusted RA7IM code may appear here.
Skills cannot register, replace, or execute capabilities.
This module is metadata-only: it does not execute skill code.
"""

from copy import deepcopy


CAPABILITY_SPECS = {
    "project.files.list": {
        "name": "استعراض ملفات المشروع",
        "category": "project_files",
        "description": "عرض الملفات الموجودة داخل مساحة المشاريع.",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.read": {
        "name": "قراءة ملف مشروع",
        "category": "project_files",
        "description": "قراءة ملف نصي مسموح داخل مساحة المشاريع.",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.search": {
        "name": "البحث داخل ملفات المشروع",
        "category": "project_files",
        "description": "البحث النصي داخل ملفات مساحة المشاريع.",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.create": {
        "name": "إنشاء ملف مشروع",
        "category": "project_files",
        "description": "إنشاء ملف جديد دون استبدال ملف موجود.",
        "available": True,
        "side_effects": True,
        "stage_execution": False,
        "requires_approval": True,
    },
}


def list_capabilities():
    """Return descriptions of trusted internal capabilities only."""
    return {
        "capabilities": [
            {"id": capability_id, **deepcopy(spec)}
            for capability_id, spec in sorted(CAPABILITY_SPECS.items())
        ],
        "count": len(CAPABILITY_SPECS),
        "dynamic_registration": False,
        "skill_registration_allowed": False,
        "skill_code_executed": False,
    }


def get_capability(capability_id):
    """Look up a capability without executing it."""
    if not isinstance(capability_id, str):
        return None

    spec = CAPABILITY_SPECS.get(capability_id)
    if spec is None:
        return None

    return {"id": capability_id, **deepcopy(spec)}


def resolve_stage_capability(capability_id):
    """
    Stage execution is deliberately unavailable.
    Existing project tools are support capabilities, not skill runners.
    """
    return None


def register_capability(*args, **kwargs):
    raise PermissionError(
        "Capability registration is restricted to trusted RA7IM code."
    )
