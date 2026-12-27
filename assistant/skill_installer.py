"""Validate and safely extract uploaded skill ZIP archives.

The installer only stages files. It never imports or executes skill content.
"""

import io
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from threading import RLock

import yaml


MAX_FILES = 200
MAX_TOTAL_SIZE = 50 * 1024 * 1024
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
MAX_DESCRIPTION_LENGTH = 1024
SKILL_NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\\Z")
_INSTALL_LOCK = RLock()


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ValueError("مفتاح YAML غير صالح") from exc
        if duplicate:
            raise ValueError("ترويسة YAML تحتوي على مفتاح مكرر")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _safe_archive_path(name):
    if not isinstance(name, str) or not name or "\\\\" in name or "\\x00" in name:
        raise ValueError("مسار ملف غير صالح")
    if name.startswith("/") or re.match(r"^[a-zA-Z]:", name):
        raise ValueError("مسار مطلق أو مسار Windows غير مسموح")

    raw_parts = name.rstrip("/").split("/")
    if not raw_parts or any(part in ("", ".", "..") for part in raw_parts):
        raise ValueError("الأرشيف يحتوي على مسار غير آمن")
    for part in raw_parts:
        if ":" in part or part.endswith((".", " ")):
            raise ValueError("اسم ملف غير متوافق مع أنظمة الملفات")
        if any(ord(char) < 32 for char in part):
            raise ValueError("اسم ملف يحتوي على محارف تحكم")
    return PurePosixPath(*raw_parts)


def _parse_skill_metadata(skill_text):
    header = re.match(
        r"\\A---[ \\t]*\\r?\\n(.*?)\\r?\\n---(?:\\r?\\n|$)",
        skill_text,
        re.DOTALL,
    )
    if not header:
        raise ValueError("ترويسة YAML غير موجودة أو غير صالحة في SKILL.md")

    try:
        metadata = yaml.load(header.group(1), Loader=_UniqueKeySafeLoader)
    except yaml.YAMLError as exc:
        raise ValueError("ترويسة YAML غير صالحة في SKILL.md") from exc
    if not isinstance(metadata, dict):
        raise ValueError("يجب أن تكون ترويسة SKILL.md خريطة YAML")

    name = metadata.get("name")
    description = metadata.get("description")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("اسم المهارة name مفقود أو غير صالح")
    name = name.strip()
    if len(name) > 64 or not SKILL_NAME_PATTERN.fullmatch(name) or "--" in name:
        raise ValueError(
            "اسم المهارة يجب أن يتكون من أحرف إنجليزية صغيرة وأرقام وشرطات مفردة (حتى 64 حرفًا)"
        )

    if not isinstance(description, str) or not description.strip():
        raise ValueError("وصف المهارة description مفقود أو غير صالح")
    description = description.strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise ValueError("وصف المهارة يتجاوز 1024 حرفًا")

    skill_id = metadata.get("id", name)
    if not isinstance(skill_id, str) or not SKILL_NAME_PATTERN.fullmatch(skill_id):
        raise ValueError("معرّف المهارة id غير صالح")
    return {
        "name": name,
        "description": description,
        "id": skill_id,
    }


def inspect_skill_zip(data):
    if not data or not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError("ملف ZIP غير صالح")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if not entries or len(entries) > MAX_FILES:
            raise ValueError("عدد الملفات يتجاوز الحد المسموح أو الأرشيف فارغ")

        total_size = 0
        file_entries = []
        directory_entries = []
        seen_paths = set()
        seen_casefold = set()

        for entry in entries:
            path = _safe_archive_path(entry.filename)
            normalized = path.as_posix()
            if normalized in seen_paths or normalized.casefold() in seen_casefold:
                raise ValueError("الأرشيف يحتوي على مسارات مكررة أو متعارضة")
            seen_paths.add(normalized)
            seen_casefold.add(normalized.casefold())

            mode = entry.external_attr >> 16
            file_type = stat.S_IFMT(mode)
            if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("نوع ملف خاص أو رابط رمزي غير مسموح داخل الأرشيف")
            if entry.is_dir() and file_type == stat.S_IFREG:
                raise ValueError("نوع مجلد غير متوافق")
            if not entry.is_dir() and file_type == stat.S_IFDIR:
                raise ValueError("نوع ملف غير متوافق")

            if entry.is_dir():
                directory_entries.append((entry, path))
                continue

            if entry.file_size > MAX_FILE_SIZE:
                raise ValueError("أحد الملفات يتجاوز الحجم المسموح")
            total_size += entry.file_size
            if total_size > MAX_TOTAL_SIZE:
                raise ValueError("الحجم الإجمالي بعد فك الضغط كبير جدًا")
            if entry.file_size and entry.compress_size == 0:
                raise ValueError("نسبة ضغط غير صالحة")
            if entry.compress_size and (
                entry.file_size / entry.compress_size > MAX_COMPRESSION_RATIO
            ):
                raise ValueError("نسبة ضغط الملف مرتفعة بشكل غير آمن")
            file_entries.append((entry, path))

        if not file_entries:
            raise ValueError("الأرشيف لا يحتوي على ملفات")

        # Accept either a ZIP containing SKILL.md at its root, or one
        # conventional wrapper directory containing the whole skill.
        first_parts = {path.parts[0] for _, path in file_entries}
        strip_wrapper = (
            len(first_parts) == 1
            and all(len(path.parts) > 1 for _, path in file_entries)
        )
        wrapper = next(iter(first_parts)) if strip_wrapper else None

        normalized_files = []
        skill_entry = None
        normalized_names = set()
        for entry, path in file_entries:
            relative = PurePosixPath(*path.parts[1:]) if wrapper else path
            if not relative.parts:
                raise ValueError("بنية مجلد المهارة غير صالحة")
            relative_name = relative.as_posix()
            if relative_name in normalized_names or relative_name.casefold() in {
                item.casefold() for item in normalized_names
            }:
                raise ValueError("توجد أسماء ملفات متكررة بعد إزالة مجلد ZIP الخارجي")
            normalized_names.add(relative_name)
            normalized_files.append((entry, relative))
            if relative_name == "SKILL.md":
                skill_entry = entry

        if skill_entry is None:
            raise ValueError("يجب أن يوجد SKILL.md في جذر مجلد المهارة")

        try:
            skill_text = archive.read(skill_entry).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("ملف SKILL.md ليس بترميز UTF-8") from exc
        if not skill_text.strip():
            raise ValueError("ملف SKILL.md فارغ")

        metadata = _parse_skill_metadata(skill_text)

        # Directory entries are checked and normalized too, so extraction
        # cannot create a path that conflicts with a file or escapes staging.
        normalized_dirs = []
        for _, path in directory_entries:
            relative = PurePosixPath(*path.parts[1:]) if wrapper and path.parts[0] == wrapper else path
            if relative.parts:
                normalized_dirs.append(relative)

        all_file_paths = {path.as_posix() for _, path in normalized_files}
        for directory in normalized_dirs:
            if directory.as_posix() in all_file_paths:
                raise ValueError("تعارض بين ملف ومجلد داخل الأرشيف")

        return {
            "files": [path.as_posix() for _, path in normalized_files],
            "file_count": len(normalized_files),
            "total_size": total_size,
            "skill_file": "SKILL.md",
            "skill_text": skill_text,
            "metadata": metadata,
            "wrapper": wrapper,
        }


def install_skill(data, skills_root):
    inspected = inspect_skill_zip(data)
    root = Path(skills_root).resolve()
    root.mkdir(parents=True, exist_ok=True)

    skill_name = inspected["metadata"]["name"]
    destination = root / skill_name

    with _INSTALL_LOCK:
        if destination.exists() or destination.is_symlink():
            raise ValueError("توجد مهارة بهذا الاسم مسبقًا")

        staging = Path(tempfile.mkdtemp(
            prefix=".install-" + skill_name + "-",
            dir=str(root),
        ))
        try:
            actual_total_size = 0
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for entry in archive.infolist():
                    path = _safe_archive_path(entry.filename)
                    if entry.is_dir():
                        continue
                    if inspected["wrapper"]:
                        path = PurePosixPath(*path.parts[1:])

                    target = staging.joinpath(*path.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)

                    actual_file_size = 0
                    with archive.open(entry) as source, target.open("xb") as output:
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            actual_file_size += len(chunk)
                            actual_total_size += len(chunk)
                            if actual_file_size > MAX_FILE_SIZE:
                                raise ValueError("تجاوز الملف الحد الأقصى للحجم أثناء الاستخراج")
                            if actual_total_size > MAX_TOTAL_SIZE:
                                raise ValueError("تجاوزت الملفات الحد الإجمالي للحجم أثناء الاستخراج")
                            output.write(chunk)

                    if actual_file_size != entry.file_size:
                        raise ValueError("حجم الملف المستخرج لا يطابق الحجم المعلن")

            skill_file = staging / "SKILL.md"
            if not skill_file.is_file() or skill_file.is_symlink():
                raise ValueError("ملف SKILL.md لم يُثبت في جذر المهارة")

            # Validate the installed copy, not just ZIP metadata.
            installed_text = skill_file.read_text(encoding="utf-8-sig")
            installed_metadata = _parse_skill_metadata(installed_text)
            if installed_metadata != inspected["metadata"]:
                raise ValueError("بيانات المهارة تغيرت أثناء الاستخراج")

            staging.rename(destination)
            return {
                "name": skill_name,
                "id": inspected["metadata"]["id"],
                "description": inspected["metadata"]["description"],
                "path": str(destination),
                "file_count": inspected["file_count"],
                "total_size": inspected["total_size"],
            }
        except Exception:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            raise
