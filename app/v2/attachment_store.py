"""Canonical attachment paths and the on-disk attachment directory.

Attachments are stored outside SQLite under a single root.  The database keeps
metadata only; stored_name is a canonical relative POSIX path below that root.
Every backup and restore path goes through this module so a malformed database
row cannot escape the attachment root or target an arbitrary file.

The functions are deliberately read-only/lexical where possible.  They do not
create directories unless the caller explicitly asks for it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ATTACHMENT_DIR_ENV = "HEPHAESTUS_ATTACHMENT_DIR"
ATTACHMENT_DIR_NAME = "attachments"
_MAX_STORED_NAME = 255
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_RESERVED_RE = re.compile(
    r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])([.].*)?$", re.IGNORECASE
)


class AttachmentPathError(ValueError):
    """A stored attachment name is not a safe relative path."""


def default_attachment_root(database_path: str | Path) -> Path:
    """Return the configured attachment root for a database file."""
    override = os.environ.get(ATTACHMENT_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path(database_path).expanduser().resolve().parent / ATTACHMENT_DIR_NAME


def normalize_stored_name(value: object) -> str:
    """Return the canonical relative POSIX path for a stored attachment.

    Rejects absolute paths, drive/UNC paths, dot segments, ADS/colon
    components, trailing dots/spaces, control characters and Windows reserved
    device names.  Backslashes are accepted only as separators and are
    canonicalised to a forward slash.
    """
    if not isinstance(value, str):
        raise AttachmentPathError("附件路径必须是文本。")
    raw = value.strip()
    if not raw or raw != value:
        raise AttachmentPathError("附件路径为空或包含首尾空白。")
    if chr(0) in raw:
        raise AttachmentPathError("附件路径包含 NUL 字符。")
    text = raw.replace(chr(92), "/")
    if text.startswith("/") or text.startswith("//"):
        raise AttachmentPathError("附件路径不能是绝对路径。")
    if _DRIVE_RE.match(text):
        raise AttachmentPathError("附件路径不能包含盘符。")
    parts: list[str] = []
    for part in text.split("/"):
        if not part or part in {".", ".."}:
            raise AttachmentPathError("附件路径不能包含空段、. 或 ..。")
        if any(ord(char) < 32 or ord(char) == 127 for char in part):
            raise AttachmentPathError("附件路径包含控制字符。")
        if ":" in part:
            raise AttachmentPathError("附件路径不能包含冒号或备用数据流。")
        if part.endswith(" ") or part.endswith("."):
            raise AttachmentPathError("附件路径不能以空格或点结尾。")
        if _RESERVED_RE.match(part):
            raise AttachmentPathError("附件路径不能使用 Windows 保留设备名。")
        parts.append(part)
    if not parts:
        raise AttachmentPathError("附件路径为空。")
    normalized = "/".join(parts)
    if len(normalized) > _MAX_STORED_NAME:
        raise AttachmentPathError("附件路径过长。")
    return normalized


def resolve_attachment_root(root: str | Path) -> Path:
    """Resolve a root and reject a symbolic-link root itself."""
    candidate = Path(root).expanduser()
    if candidate.is_symlink():
        raise AttachmentPathError("附件根目录不能是符号链接。")
    return candidate.resolve()


def attachment_path(root: str | Path, stored_name: str) -> Path:
    """Resolve a stored name below root without allowing escape.

    The lexical check catches dot segments and absolute names; the resolved
    check catches an existing symbolic-link component.  The returned path may
    not exist yet, but every existing component is checked for symlinks.
    """
    root_path = resolve_attachment_root(root)
    normalized = normalize_stored_name(stored_name)
    current = root_path
    for part in normalized.split("/"):
        current = current / part
        if current.is_symlink():
            raise AttachmentPathError("附件路径包含符号链接。")
    resolved = current.resolve()
    try:
        resolved.relative_to(root_path)
    except ValueError as exc:
        raise AttachmentPathError("附件路径越界。") from exc
    return resolved


def ensure_attachment_root(root: str | Path) -> Path:
    """Create and return a real (non-symlink) attachment root."""
    candidate = Path(root).expanduser()
    if candidate.is_symlink():
        raise AttachmentPathError("附件根目录不能是符号链接。")
    try:
        candidate.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AttachmentPathError("无法创建附件目录。") from exc
    if candidate.is_symlink() or not candidate.is_dir():
        raise AttachmentPathError("附件路径不是普通目录。")
    return candidate.resolve()
