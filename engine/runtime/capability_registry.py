"""
Trusted RA7IM capability catalog.

This module describes capabilities implemented by RA7IM code. It does not
execute skills, and untrusted skills cannot register or replace capabilities.
"""

from copy import deepcopy


CAPABILITY_SPECS = {
    "workspace.files.list": {
        "name": "استعراض مساحة المهمة",
        "category": "workspace",
        "description": "استعراض ملفات مساحة المهمة دون كشف الروابط الرمزية.",
        "tool": "list_task_workspace_files",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "workspace.files.read": {
        "name": "قراءة ملفات مساحة المهمة",
        "category": "workspace",
        "description": "قراءة ملفات المهارة والمراجع والمدخلات والنتائج.",
        "tool": "read_task_workspace_file",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "workspace.files.write": {
        "name": "كتابة ملفات مساحة المهمة",
        "category": "workspace",
        "description": "إنشاء أو تحديث ملفات العمل والمخرجات داخل الحدود المسموحة.",
        "tool": "write_task_workspace_file",
        "available": True,
        "side_effects": True,
        "stage_execution": False,
        "requires_approval": True,
    },
    "project.files.list": {
        "name": "استعراض ملفات المشروع",
        "category": "project_files",
        "description": "عرض الملفات الموجودة داخل مساحة المشاريع.",
        "tool": "list_project_files",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.read": {
        "name": "قراءة ملف مشروع",
        "category": "project_files",
        "description": "قراءة ملف نصي مسموح داخل مساحة المشاريع.",
        "tool": "read_project_file",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.search": {
        "name": "البحث داخل ملفات المشروع",
        "category": "project_files",
        "description": "البحث النصي داخل ملفات مساحة المشاريع.",
        "tool": "search_project_files",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "project.files.create": {
        "name": "إنشاء ملف مشروع",
        "category": "project_files",
        "description": "إنشاء ملف جديد دون استبدال ملف موجود.",
        "tool": "write_project_file",
        "available": True,
        "side_effects": True,
        "stage_execution": False,
        "requires_approval": True,
    },
    "environment.discover": {
        "name": "اكتشاف بيئة التنفيذ",
        "category": "environment",
        "description": "فحص البرامج والمكتبات المطلوبة دون تثبيت أي شيء.",
        "tool": "check_skill_environment",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "media.discover": {
        "name": "اكتشاف قدرات الوسائط",
        "category": "media",
        "description": "كشف FFmpeg وFFprobe والمشفّرات والفلاتر المتاحة فعليًا.",
        "tool": "discover_media_capabilities",
        "availability_source": "runtime_probe",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "media.inspect": {
        "name": "فحص ملف وسائط",
        "category": "media",
        "description": "قراءة خصائص ملف صوت أو فيديو داخل مساحة المهمة.",
        "tool": "inspect_media",
        "availability_source": "ffprobe",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
    "media.render": {
        "name": "رندر ومعالجة الوسائط",
        "category": "media",
        "description": "تنفيذ أوامر رندر موثقة ضمن مراحل المهمة وبعد موافقة المستخدم والتحقق من المخرجات.",
        "tool": "execute_skill_stage",
        "availability_source": "ffmpeg",
        "available": True,
        "side_effects": True,
        "stage_execution": True,
        "requires_approval": True,
    },
    "execution.stage": {
        "name": "تنفيذ مرحلة مهمة",
        "category": "execution",
        "description": "تنفيذ مرحلة واحدة من خطة تمت مراجعتها والموافقة عليها.",
        "tool": "execute_skill_stage",
        "available": True,
        "side_effects": True,
        "stage_execution": True,
        "requires_approval": True,
    },
    "execution.verify": {
        "name": "التحقق من مخرجات المهمة",
        "category": "execution",
        "description": "التحقق من ملفات ومخرجات المراحل بعد التنفيذ.",
        "tool": "verify_skill_task",
        "available": True,
        "side_effects": False,
        "stage_execution": False,
        "requires_approval": False,
    },
}


def list_capabilities():
    """Return trusted capability descriptions only."""
    capabilities = [
        {"id": capability_id, **deepcopy(spec)}
        for capability_id, spec in sorted(CAPABILITY_SPECS.items())
    ]
    return {
        "capabilities": capabilities,
        "count": len(capabilities),
        "dynamic_registration": False,
        "skill_registration_allowed": False,
        "skill_code_executed": False,
    }


def get_capability(capability_id):
    if not isinstance(capability_id, str):
        return None
    spec = CAPABILITY_SPECS.get(capability_id)
    return {"id": capability_id, **deepcopy(spec)} if spec else None


def resolve_stage_capability(capability_id):
    """Stage execution remains behind the explicit task approval route."""
    return None


def register_capability(*args, **kwargs):
    raise PermissionError(
        "Capability registration is restricted to trusted RA7IM code."
    )
