"""
RA7IM trusted stage adapter registry.

Adapters are defined only by trusted RA7IM code.
Skills cannot register, replace, or invoke arbitrary adapters.
This initial version resolves metadata only and does not execute stages.
"""

from copy import deepcopy


ADAPTER_SPECS = {
    "project.files.inspect": {
        "name": "فحص ملفات المشروع",
        "capability_id": "project.files.list",
        "category": "project_files",
        "available": True,
        "stage_execution": False,
        "requires_approval": False,
        "side_effects": False,
    },
    "project.files.read": {
        "name": "قراءة ملف من المشروع",
        "capability_id": "project.files.read",
        "category": "project_files",
        "available": True,
        "stage_execution": False,
        "requires_approval": False,
        "side_effects": False,
    },
    "project.files.search": {
        "name": "البحث في ملفات المشروع",
        "capability_id": "project.files.search",
        "category": "project_files",
        "available": True,
        "stage_execution": False,
        "requires_approval": False,
        "side_effects": False,
    },
    "project.files.create": {
        "name": "إنشاء ملف في المشروع",
        "capability_id": "project.files.create",
        "category": "project_files",
        "available": True,
        "stage_execution": False,
        "requires_approval": True,
        "side_effects": True,
    },
}


def list_adapters():
    """Return trusted adapter metadata without executing anything."""
    return {
        "adapters": [
            {"id": adapter_id, **deepcopy(spec)}
            for adapter_id, spec in sorted(ADAPTER_SPECS.items())
        ],
        "count": len(ADAPTER_SPECS),
        "dynamic_registration": False,
        "skill_registration_allowed": False,
        "execution_enabled": False,
    }


def get_adapter(adapter_id):
    """Look up a trusted adapter definition."""
    if not isinstance(adapter_id, str):
        return None

    spec = ADAPTER_SPECS.get(adapter_id)
    if spec is None:
        return None

    return {"id": adapter_id, **deepcopy(spec)}


def resolve_stage_adapter(adapter_id):
    """
    Stage execution remains disabled.
    Metadata lookup must never be treated as execution permission.
    """
    return None


def register_adapter(*args, **kwargs):
    raise PermissionError(
        "Adapter registration is restricted to trusted RA7IM code."
    )


def execute_stage(*args, **kwargs):
    raise PermissionError(
        "Stage execution is disabled. No execution runner is registered."
    )
