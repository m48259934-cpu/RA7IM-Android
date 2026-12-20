"""Safe access to the pinned local multilingual-e5-small model files."""
from pathlib import Path, PurePosixPath

MODEL_ROOT = Path(__file__).resolve().parent.parent / "storage" / "models" / "multilingual-e5-small"
MAX_MODEL_FILE_BYTES = 256 * 1024 * 1024


def resolve_model_file(relative_path, model_root=None):
    """Resolve one regular model file without allowing traversal or symlinks."""
    if not isinstance(relative_path, str) or not relative_path or "\\" in relative_path:
        raise ValueError("Invalid model file path")
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("Invalid model file path")
    root = Path(model_root) if model_root is not None else MODEL_ROOT
    if any(path.is_symlink() for path in (root, root.parent, root.parent.parent)):
        raise ValueError("Symbolic links are not allowed in the model directory")
    if not root.is_dir():
        raise FileNotFoundError("Local embedding model is not installed")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symbolic links are not allowed in model files")
    target = current.resolve(strict=True)
    resolved_root = root.resolve(strict=True)
    try:
        target.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("Model file path escapes its directory") from exc
    if not target.is_file():
        raise FileNotFoundError("Model file not found")
    size = target.stat().st_size
    if size <= 0 or size > MAX_MODEL_FILE_BYTES:
        raise ValueError("Model file size is invalid")
    return target
