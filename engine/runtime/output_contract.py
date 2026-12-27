"""Canonical contract for user-visible task output paths."""
from pathlib import PurePosixPath

BLOCKED_NAMES = {
    ".env", ".env.local", "env.sh", "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519",
}
BLOCKED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def validate_output_path(value):
    """Validate a canonical workspace-relative path below outputs/."""
    if (
        not isinstance(value, str) or not value or len(value) > 1000
        or value != value.strip() or "\\" in value or "\x00" in value
    ):
        raise ValueError("Invalid output path")
    path = PurePosixPath(value)
    parts = path.parts
    if (
        path.is_absolute() or len(parts) < 2 or parts[0] != "outputs"
        or path.as_posix() != value
        or any(
            part in ("", ".", "..") or part.startswith(".")
            or part.casefold() in BLOCKED_NAMES
            or PurePosixPath(part).suffix.casefold() in BLOCKED_SUFFIXES
            for part in parts
        )
    ):
        raise ValueError("Output path must be a safe path below outputs/")
    return value
