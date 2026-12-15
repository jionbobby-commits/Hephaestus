"""Attachment lifecycle for V2 notes: upload, verified reads and safe deletion.

The canonical path rules live in attachment_store.py.  This module adds the
service layer: bounded streaming uploads, magic-byte MIME detection, database
registration, integrity checks before serving and link-counted deletion.
"""
from __future__ import annotations

import codecs
import hashlib
import logging
import os
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from fastapi import UploadFile
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.v2.attachment_store import (
    ATTACHMENT_DIR_ENV,
    AttachmentPathError,
    attachment_path,
    default_attachment_root,
    ensure_attachment_root,
    resolve_attachment_root,
)
from app.v2.contracts import AttachmentDeleteRead, AttachmentRead, utc_now_iso
from app.v2.models import AttachmentV2, NoteV2, v2_note_attachments

LOGGER = logging.getLogger("hephaestus.attachments")

MAX_UPLOAD_ENV = "HEPHAESTUS_ATTACHMENT_MAX_BYTES"
DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_MULTIPART_OVERHEAD_ALLOWANCE = 64 * 1024
_CHUNK_SIZE = 1024 * 1024
_SNIFF_SIZE = 4096
_MAX_ORIGINAL_NAME = 255

_SAFE_IMAGE_MIMES = frozenset({
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/bmp",
})
_SAFE_SERVED_MIMES = frozenset({
    *_SAFE_IMAGE_MIMES,
    "audio/mpeg",
    "audio/wav",
    "audio/ogg",
    "audio/flac",
    "audio/mp4",
    "application/pdf",
    "application/octet-stream",
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
})
_OOXML = {
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "document"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "document"),
}
_RESERVED_NAME_RE = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])([.].*)?$", re.IGNORECASE)


class AttachmentError(Exception):
    """A user-facing attachment failure with a stable code and HTTP status."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class AttachmentFile:
    path: Path
    media_type: str
    headers: dict[str, str]


def begin_immediate_write(session: Session) -> None:
    """Serialize attachment metadata mutations before reading link counts.

    SQLite's default deferred transaction lets two sessions read the same link
    count before either writes.  Starting an IMMEDIATE transaction acquires the
    write reservation up front, so count-and-delete decisions are serialized by
    SQLite itself.  A session opened only by prior reads is ended first; pending
    uncommitted writes are never committed silently.
    """
    bind = session.get_bind()
    dialect = getattr(bind, "dialect", None)
    if dialect is None or dialect.name != "sqlite":
        return
    if session.in_transaction():
        if session.new or session.dirty or session.deleted:
            raise AttachmentError(
                "database_busy",
                "当前会话存在未提交修改，无法安全开始删除事务。",
                409,
            )
        session.commit()
    try:
        session.execute(text("BEGIN IMMEDIATE"))
    except OperationalError as exc:
        session.rollback()
        raise AttachmentError("database_locked", "数据库正忙，请稍后重试。", 503) from exc


def remove_attachment_files(session: Session, stored_names: list[str] | tuple[str, ...]) -> None:
    """Best-effort removal of files whose metadata was already committed as deleted.

    This must run only after the database transaction commits.  If the process
    stops between commit and unlink, the only residue is an unreferenced file;
    no database row can point at a missing file, and other files are never
    touched.  Every path still goes through the attachment root containment
    checks before unlinking.
    """
    names = list(dict.fromkeys(str(name) for name in stored_names if name))
    if not names:
        return
    try:
        root = _attachment_root(session, create=False)
    except AttachmentError as exc:
        LOGGER.warning("附件元数据已删除，但无法定位附件根目录，文件保留：%s", exc.message)
        return
    for stored_name in names:
        try:
            path = attachment_path(root, stored_name)
            if not path.exists():
                continue
            if not path.is_file():
                LOGGER.warning("附件元数据已删除，但存储路径不是普通文件，已跳过 stored_name=%s", stored_name)
                continue
            path.unlink()
        except AttachmentPathError:
            LOGGER.warning("附件元数据已删除，但存储路径不安全，已跳过 stored_name=%s", stored_name)
        except FileNotFoundError:
            continue
        except OSError:
            LOGGER.warning("附件元数据已删除，但附件文件清理失败 stored_name=%s", stored_name)


def get_max_upload_bytes() -> int:
    raw = os.environ.get(MAX_UPLOAD_ENV, "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value > 0:
            return value
    return DEFAULT_MAX_UPLOAD_BYTES


def get_max_upload_body_bytes() -> int:
    """Whole multipart request budget, including boundaries and part headers."""
    return get_max_upload_bytes() + _MULTIPART_OVERHEAD_ALLOWANCE


def _human_size(limit: int) -> str:
    if limit >= 1024 * 1024:
        return f"{limit / (1024 * 1024):.1f} MB"
    if limit >= 1024:
        return f"{limit / 1024:.1f} KB"
    return f"{limit} 字节"


def _validate_original_name(filename: str | None) -> str:
    if not isinstance(filename, str):
        raise AttachmentError("invalid_filename", "请选择要上传的文件。", 422)
    name = unicodedata.normalize("NFC", filename.strip())
    if not name or name in {".", ".."}:
        raise AttachmentError("invalid_filename", "附件文件名无效。", 422)
    if len(name) > _MAX_ORIGINAL_NAME:
        raise AttachmentError("invalid_filename", "附件文件名过长。", 422)
    if any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise AttachmentError("invalid_filename", "附件文件名包含控制字符。", 422)
    if any(char in name for char in ("/", chr(92), ":")):
        raise AttachmentError("invalid_filename", "附件文件名不能包含路径分隔符或冒号。", 422)
    if name.endswith(".") or name.endswith(" "):
        raise AttachmentError("invalid_filename", "附件文件名不能以点或空格结尾。", 422)
    if _RESERVED_NAME_RE.match(name):
        raise AttachmentError("invalid_filename", "附件文件名不能使用系统保留名称。", 422)
    return name


def _session_database_path(session: Session) -> Path | None:
    bind = session.get_bind()
    url = getattr(bind, "url", None)
    if url is None or url.get_backend_name() != "sqlite":
        return None
    database = url.database
    if not database or database == ":memory:":
        return None
    return Path(database)


def _attachment_root(session: Session, *, create: bool) -> Path:
    override = os.environ.get(ATTACHMENT_DIR_ENV, "").strip()
    database_path = _session_database_path(session)
    if override:
        candidate = Path(override).expanduser()
    elif database_path is not None:
        candidate = default_attachment_root(database_path)
    else:
        raise AttachmentError(
            "attachment_storage_unavailable",
            "当前数据库没有对应的附件目录，且未配置 HEPHAESTUS_ATTACHMENT_DIR。",
            503,
        )
    try:
        return ensure_attachment_root(candidate) if create else resolve_attachment_root(candidate)
    except AttachmentPathError as exc:
        raise AttachmentError("attachment_storage_unavailable", f"附件目录不可用：{exc}", 503) from exc


def _looks_like_text(head: bytes) -> bool:
    if not head or b"\x00" in head:
        return False
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    try:
        text = decoder.decode(head, final=False)
    except UnicodeDecodeError:
        return False
    return not any(ord(char) < 32 and char not in "\t\n\r\f" for char in text)


def _sniff_attachment(head: bytes, original_name: str) -> tuple[str, str, str]:
    """Return (mime, kind, extension) based on content, never client headers."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "image", ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "image", ".jpg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "image", ".gif"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "image", ".webp"
    if head.startswith(b"BM") and len(head) >= 14:
        return "image/bmp", "image", ".bmp"
    if head.startswith(b"%PDF-"):
        return "application/pdf", "document", ".pdf"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav", "audio", ".wav"
    if head.startswith(b"OggS"):
        return "audio/ogg", "audio", ".ogg"
    if head.startswith(b"fLaC"):
        return "audio/flac", "audio", ".flac"
    if head.startswith(b"ID3") or (
        len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0 and (head[1] & 0x06) != 0
    ):
        return "audio/mpeg", "audio", ".mp3"
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in {b"M4A ", b"M4B "}:
        return "audio/mp4", "audio", ".m4a"
    suffix = Path(original_name).suffix.lower()
    if head.startswith(b"PK\x03\x04") and suffix in _OOXML:
        mime, kind = _OOXML[suffix]
        return mime, kind, suffix
    if _looks_like_text(head):
        # HTML/SVG/JS are deliberately flattened to plain text and are never
        # served inline by the content endpoint.
        return "text/plain", "document", ".txt"
    return "application/octet-stream", "other", ".bin"


def _safe_media_type(attachment: AttachmentV2) -> str:
    mime = str(attachment.mime or "").strip().lower()
    if mime in _SAFE_SERVED_MIMES:
        return mime
    return "application/octet-stream"


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(_CHUNK_SIZE)
                if not chunk:
                    break
                hasher.update(chunk)
    except OSError as exc:
        raise AttachmentError("attachment_file_unreadable", "无法读取附件文件。", 409) from exc
    return hasher.hexdigest()


def _linked_attachment(session: Session, note_id: str, attachment_id: str) -> AttachmentV2 | None:
    return session.scalar(
        select(AttachmentV2)
        .join(v2_note_attachments, AttachmentV2.id == v2_note_attachments.c.attachment_id)
        .where(
            v2_note_attachments.c.note_id == note_id,
            AttachmentV2.id == attachment_id,
        )
    )


def _expire_note_attachments(session: Session, note: NoteV2) -> None:
    try:
        session.expire(note, ["attachments"])
    except Exception:  # noqa: BLE001 - cache invalidation only
        pass


def _verified_path(session: Session, attachment: AttachmentV2) -> Path:
    root = _attachment_root(session, create=False)
    try:
        path = attachment_path(root, attachment.stored_name)
    except AttachmentPathError as exc:
        raise AttachmentError("attachment_path_invalid", "附件存储路径无效，已拒绝访问。", 409) from exc
    try:
        if not path.is_file():
            raise AttachmentError("attachment_file_missing", "附件文件不存在或已被移动。", 409)
        size = path.stat().st_size
    except OSError as exc:
        raise AttachmentError("attachment_file_unreadable", "无法读取附件文件。", 409) from exc
    if size != int(attachment.size):
        raise AttachmentError("attachment_integrity_failed", "附件大小与记录不一致，文件可能已被修改。", 409)
    if _sha256_file(path).lower() != str(attachment.sha256).lower():
        raise AttachmentError("attachment_integrity_failed", "附件 SHA256 校验失败，文件可能已被修改。", 409)
    return path


def _content_disposition(filename: str, inline: bool) -> str:
    fallback = "".join(
        char if 32 <= ord(char) < 127 and char not in {'"', chr(92)} else "_"
        for char in filename
    ).strip() or "attachment"
    encoded = quote(filename, safe="")
    disposition = "inline" if inline else "attachment"
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"


def _response_headers(filename: str, inline: bool) -> dict[str, str]:
    return {
        "Content-Disposition": _content_disposition(filename, inline),
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "private, no-store",
        "Cross-Origin-Resource-Policy": "same-origin",
    }


async def upload_attachment(
    session: Session,
    note_id: str,
    upload: UploadFile | None,
    *,
    max_bytes: int | None = None,
    content_length: int | None = None,
) -> AttachmentRead:
    """Store an uploaded file under a generated name and register it atomically."""
    if upload is None:
        raise AttachmentError("invalid_filename", "请选择要上传的文件。", 422)
    original_name = _validate_original_name(upload.filename)
    limit = get_max_upload_bytes() if max_bytes is None else int(max_bytes)
    if limit <= 0:
        limit = DEFAULT_MAX_UPLOAD_BYTES
    if content_length is not None and content_length > limit + _MULTIPART_OVERHEAD_ALLOWANCE:
        raise AttachmentError("file_too_large", f"附件大小超过限制（最大 {_human_size(limit)}）。", 413)
    known_size = getattr(upload, "size", None)
    if isinstance(known_size, int) and known_size > limit:
        raise AttachmentError("file_too_large", f"附件大小超过限制（最大 {_human_size(limit)}）。", 413)

    note = session.get(NoteV2, note_id)
    if note is None:
        raise AttachmentError("note_not_found", "笔记不存在。", 404)
    if note.is_trashed:
        raise AttachmentError("note_trashed", "回收站中的笔记为只读，恢复后才能添加附件。", 409)

    root = _attachment_root(session, create=True)
    temp_path = root / f".upload-{uuid.uuid4().hex}.tmp"
    final_path: Path | None = None
    published = False
    committed = False
    total = 0
    head = bytearray()
    hasher = hashlib.sha256()

    try:
        try:
            with temp_path.open("xb") as handle:
                while True:
                    chunk = await upload.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        raise AttachmentError(
                            "file_too_large",
                            f"附件大小超过限制（最大 {_human_size(limit)}）。",
                            413,
                        )
                    if len(head) < _SNIFF_SIZE:
                        head.extend(chunk[: _SNIFF_SIZE - len(head)])
                    hasher.update(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise AttachmentError(
                "attachment_storage_failed",
                "附件写入失败，请检查磁盘空间或附件目录权限。",
                503,
            ) from exc

        mime, kind, extension = _sniff_attachment(bytes(head), original_name)
        attachment_id = uuid.uuid4().hex
        stored_name = f"{attachment_id}{extension}"
        try:
            final_path = attachment_path(root, stored_name)
        except AttachmentPathError as exc:
            raise AttachmentError("attachment_storage_unavailable", f"附件存储路径无效：{exc}", 503) from exc
        if final_path.exists():
            raise AttachmentError("attachment_storage_conflict", "附件存储冲突，请重试。", 503)

        try:
            os.replace(temp_path, final_path)
        except OSError as exc:
            raise AttachmentError(
                "attachment_storage_failed",
                "附件写入失败，请检查磁盘空间或附件目录权限。",
                503,
            ) from exc
        published = True

        created_at = utc_now_iso()
        digest = hasher.hexdigest()
        attachment = AttachmentV2(
            id=attachment_id,
            original_name=original_name,
            mime=mime,
            size=total,
            sha256=digest,
            kind=kind,
            stored_name=stored_name,
            created_at=created_at,
        )
        session.add(attachment)
        try:
            session.flush()
            session.execute(
                insert(v2_note_attachments).values(note_id=note_id, attachment_id=attachment_id)
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise AttachmentError("attachment_conflict", "附件保存失败，请重试。", 409) from exc
        except Exception:
            session.rollback()
            raise
        committed = True
        _expire_note_attachments(session, note)
        return AttachmentRead(
            id=attachment_id,
            original_name=original_name,
            mime=mime,
            size=total,
            sha256=digest,
            kind=kind,
            created_at=created_at,
        )
    finally:
        if not committed:
            leftovers: list[Path] = [temp_path]
            if published and final_path is not None:
                leftovers.append(final_path)
            for leftover in leftovers:
                try:
                    leftover.unlink(missing_ok=True)
                except OSError:
                    LOGGER.warning("附件写入失败后的临时文件清理失败 path=%s", leftover.name)


def prepare_attachment_content(
    session: Session,
    note_id: str,
    attachment_id: str,
    *,
    allow_inline: bool,
) -> AttachmentFile:
    """Verify ownership and on-disk integrity before a file is served."""
    note = session.get(NoteV2, note_id)
    if note is None:
        raise AttachmentError("note_not_found", "笔记不存在。", 404)
    attachment = _linked_attachment(session, note_id, attachment_id)
    if attachment is None:
        raise AttachmentError("attachment_not_found", "附件不存在或不属于该笔记。", 404)
    path = _verified_path(session, attachment)
    media_type = _safe_media_type(attachment)
    inline = bool(
        allow_inline
        and attachment.kind == "image"
        and media_type in _SAFE_IMAGE_MIMES
    )
    return AttachmentFile(
        path=path,
        media_type=media_type,
        headers=_response_headers(attachment.original_name, inline),
    )


def delete_attachment(session: Session, note_id: str, attachment_id: str) -> AttachmentDeleteRead:
    """Detach an attachment; delete metadata and file only for its last link.

    The link count and deletion run inside one serialized SQLite write
    transaction (BEGIN IMMEDIATE).  The file is unlinked only after the commit
    succeeds, so a database failure can never leave a live attachment row whose
    file has already been removed.  A crash or unlink error after commit leaves
    at most an unreferenced file, never a dangling metadata row.
    """
    stored_name: str | None = None
    link_count = 0
    begin_immediate_write(session)
    try:
        note = session.get(NoteV2, note_id)
        if note is None:
            raise AttachmentError("note_not_found", "笔记不存在。", 404)
        if note.is_trashed:
            raise AttachmentError("note_trashed", "回收站中的笔记为只读，恢复后才能删除附件。", 409)
        attachment = _linked_attachment(session, note_id, attachment_id)
        if attachment is None:
            raise AttachmentError("attachment_not_found", "附件不存在或不属于该笔记。", 404)

        link_count = int(
            session.scalar(
                select(func.count())
                .select_from(v2_note_attachments)
                .where(v2_note_attachments.c.attachment_id == attachment_id)
            )
            or 0
        )
        session.execute(
            delete(v2_note_attachments).where(
                v2_note_attachments.c.note_id == note_id,
                v2_note_attachments.c.attachment_id == attachment_id,
            )
        )
        if link_count <= 1:
            stored_name = attachment.stored_name
            session.execute(delete(AttachmentV2).where(AttachmentV2.id == attachment_id))
        session.commit()
    except Exception:
        session.rollback()
        raise

    _expire_note_attachments(session, note)
    if link_count > 1:
        return AttachmentDeleteRead(
            id=attachment_id,
            detached=True,
            deleted=False,
            remaining_links=link_count - 1,
        )
    if stored_name is not None:
        remove_attachment_files(session, [stored_name])
    return AttachmentDeleteRead(
        id=attachment_id,
        detached=True,
        deleted=True,
        remaining_links=0,
    )
