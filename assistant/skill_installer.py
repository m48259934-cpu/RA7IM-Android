import io
import re
import stat
import zipfile
import tempfile
from threading import RLock
from pathlib import Path, PurePosixPath

MAX_FILES = 200
MAX_TOTAL_SIZE = 50 * 1024 * 1024
MAX_FILE_SIZE = 10 * 1024 * 1024
_INSTALL_LOCK = RLock()

def inspect_skill_zip(data):
    if not data or not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError("ملف ZIP غير صالح")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise ValueError("عدد الملفات يتجاوز الحد المسموح")

        total_size = 0
        skill_file = None
        safe_files = []

        for entry in entries:
            name = entry.filename

            if not name or "\\" in name or "\x00" in name:
                raise ValueError("مسار ملف غير صالح")

            path = PurePosixPath(name)

            if path.is_absolute() or ".." in path.parts:
                raise ValueError("الأرشيف يحتوي على مسار غير آمن")

            if re.match(r"^[a-zA-Z]:", name):
                raise ValueError("مسار Windows غير مسموح")

            mode = entry.external_attr >> 16
            file_type = stat.S_IFMT(mode)

            if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("نوع ملف خاص غير مسموح داخل الأرشيف")

            if entry.is_dir() and file_type == stat.S_IFREG:
                raise ValueError("نوع مجلد غير متوافق")

            if not entry.is_dir() and file_type == stat.S_IFDIR:
                raise ValueError("نوع ملف غير متوافق")

            if entry.is_dir():
                continue

            if entry.file_size > MAX_FILE_SIZE:
                raise ValueError("أحد الملفات يتجاوز الحجم المسموح")

            total_size += entry.file_size
            if total_size > MAX_TOTAL_SIZE:
                raise ValueError("الحجم الإجمالي بعد فك الضغط كبير جدًا")

            if entry.file_size and entry.compress_size == 0:
                raise ValueError("نسبة ضغط غير صالحة")

            safe_files.append(name)

            if path.name == "SKILL.md":
                if skill_file is not None:
                    raise ValueError("الأرشيف يحتوي على أكثر من SKILL.md")
                skill_file = name

        if skill_file is None:
            raise ValueError("لم يتم العثور على SKILL.md")

        content = archive.read(skill_file)
        if not content.strip():
            raise ValueError("ملف SKILL.md فارغ")

        try:
            skill_text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("ملف SKILL.md ليس بترميز UTF-8")

        return {
            "files": safe_files,
            "file_count": len(safe_files),
            "total_size": total_size,
            "skill_file": skill_file,
            "skill_text": skill_text,
        }


def install_skill(data, skills_root):
    inspected = inspect_skill_zip(data)
    root = Path(skills_root).resolve()
    root.mkdir(parents=True, exist_ok=True)

    skill_text = inspected["skill_text"]

    # Parse the skill's YAML frontmatter without executing its contents.
    header = re.match(
        r"\A---[ \t]*\r?\n(.*?)\r?\n---(?:\r?\n|$)",
        skill_text,
        re.DOTALL
    )
    if not header:
        raise ValueError("ترويسة YAML غير موجودة أو غير صالحة في SKILL.md")

    metadata = {}
    for line in header.group(1).splitlines():
        field = re.match(r"^([A-Za-z][A-Za-z0-9_-]*):[ \t]*(.*?)[ \t]*$", line)
        if field:
            value = field.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            metadata[field.group(1)] = value

    skill_display_name = metadata.get("name", "").strip()
    skill_id = metadata.get("id", "").strip()

    if not skill_display_name:
        raise ValueError("اسم العرض name مفقود من SKILL.md")

    if not skill_id:
        skill_id = skill_display_name

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", skill_id):
        raise ValueError("معرّف المهارة id مفقود أو غير صالح في SKILL.md")

    skill_name = skill_id

    destination = root / skill_name

    with _INSTALL_LOCK:
        if destination.exists():
            raise ValueError("توجد مهارة مثبتة بهذا الاسم مسبقًا")

        staging = Path(tempfile.mkdtemp(
            prefix=".install-" + skill_name + "-",
            dir=str(root)
        ))

        try:
            paths = [PurePosixPath(name) for name in inspected["files"]]
            first_parts = {path.parts[0] for path in paths if path.parts}
            strip_wrapper = (
                len(first_parts) == 1
                and all(len(path.parts) > 1 for path in paths)
            )
            wrapper = next(iter(first_parts)) if strip_wrapper else None

            actual_total_size = 0

            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for entry in archive.infolist():
                    if entry.is_dir():
                        continue

                    relative = PurePosixPath(entry.filename)
                    if wrapper and relative.parts[0] == wrapper:
                        relative = PurePosixPath(*relative.parts[1:])

                    target = staging.joinpath(*relative.parts)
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

            installed_skill_file = PurePosixPath(inspected["skill_file"])
            if wrapper and installed_skill_file.parts[0] == wrapper:
                installed_skill_file = PurePosixPath(*installed_skill_file.parts[1:])

            if not (staging / Path(*installed_skill_file.parts)).is_file():
                raise ValueError("ملف المهارة لم يُثبت بصورة صحيحة")

            if destination.exists():
                raise ValueError("توجد مهارة مثبتة بهذا الاسم مسبقًا")

            staging.rename(destination)

            return {
                "name": skill_name,
                "path": str(destination),
                "file_count": inspected["file_count"],
                "total_size": inspected["total_size"],
            }

        except Exception:
            if staging.exists():
                import shutil
                shutil.rmtree(staging)
            raise
