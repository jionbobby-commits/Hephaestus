"""Portable, read-only note export. Archives are built on disk for large libraries."""
from __future__ import annotations

import json
import mimetypes
import shutil
from html.parser import HTMLParser
from tempfile import SpooledTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from app.v2.attachments import AttachmentError, prepare_attachment_content
from app.v2.contracts import utc_now_iso
from app.v2.dataport import SqlAlchemyDataPort

ROOT = "Hephaestus-Export"
CHUNK = 1024 * 1024


class _Markdown(HTMLParser):
    """Convert the editor's common rich text blocks to portable Markdown."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.lists = []
        self.rows = None
        self.cells = None
        self.cell_start = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("p", "div", "blockquote", "pre"):
            self.parts.append("\n\n" + {"blockquote": "> ", "pre": "```\n"}.get(tag, ""))
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("strong", "b", "em", "i", "s", "strike", "code"):
            self.parts.append({"strong": "**", "b": "**", "em": "*", "i": "*", "s": "~~", "strike": "~~", "code": "`"}[tag])
        elif tag == "br":
            self.parts.append("  \n")
        elif tag == "hr":
            self.parts.append("\n\n---\n\n")
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
            self.parts.append("\n")
        elif tag == "li":
            if self.lists:
                self.lists[-1][1] += 1
            marker = f"{self.lists[-1][1]}. " if self.lists and self.lists[-1][0] == "ol" else "- "
            self.parts.append("\n" + "  " * max(0, len(self.lists) - 1) + marker)
        elif tag == "input" and a.get("type") == "checkbox":
            self.parts.append("[x] " if "checked" in a else "[ ] ")
        elif tag == "a":
            self.links.append(a.get("href", ""))
            self.parts.append("[")
        elif tag == "img":
            self.parts.append(f"![{a.get('alt', '')}]({a.get('src', '')})")
        elif tag == "table":
            self.rows = []
        elif tag in ("td", "th") and self.rows is not None:
            self.cell_start = len(self.parts)
        elif tag == "tr":
            self.cells = []

    def handle_endtag(self, tag):
        marks = {"strong": "**", "b": "**", "em": "*", "i": "*", "s": "~~", "strike": "~~", "code": "`"}
        if tag in marks:
            self.parts.append(marks[tag])
        elif tag == "a" and self.links:
            self.parts.append("](" + self.links.pop() + ")")
        elif tag == "pre":
            self.parts.append("\n```\n\n")
        elif tag in ("p", "div", "blockquote") or tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n\n")
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            self.parts.append("\n")
        elif tag in ("td", "th") and self.cell_start is not None and self.cells is not None:
            cell = "".join(self.parts[self.cell_start:]).strip().replace("|", "\\|").replace("\n", " ")
            del self.parts[self.cell_start:]
            self.cells.append(cell)
            self.cell_start = None
        elif tag == "tr" and self.rows is not None and self.cells is not None:
            self.rows.append(self.cells)
            self.cells = None
        elif tag == "table" and self.rows is not None:
            if self.rows:
                width = max(map(len, self.rows))
                rows = [row + [""] * (width - len(row)) for row in self.rows]
                rows.insert(1, ["---"] * width)
                self.parts.append("\n\n" + "\n".join("| " + " | ".join(row) + " |" for row in rows) + "\n\n")
            self.rows = None

    def handle_data(self, data):
        self.parts.append(data)


def markdown(html: str) -> str:
    parser = _Markdown()
    parser.feed(html or "")
    parser.close()
    return "".join(parser.parts).strip()


def _notes(port, *, ids=None, query=None, tag_id=None, favorite=None, trashed=False):
    if ids is not None:
        return [n for n in (port.get_note(i) for i in dict.fromkeys(ids)) if n.is_trashed == trashed]
    result = []
    page = 1
    while True:
        batch = port.list_notes(query=query, tag_id=tag_id, favorite=favorite, trashed=trashed, page=page, page_size=100)
        result.extend(batch.items)
        if not batch.items or page * batch.page_size >= batch.total:
            return result
        page += 1


def build_export(session, **filters):
    """Return a seekable archive and summary. The caller owns the archive."""
    port = SqlAlchemyDataPort(session)
    notes = _notes(port, **filters)
    archive = SpooledTemporaryFile(max_size=8 * CHUNK, mode="w+b")
    attachments, warnings, metadata = {}, [], []
    try:
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, allowZip64=True) as z:
            for index, note in enumerate(notes, 1):
                note_path = f"notes/note-{index:06d}.md"
                links = []
                for attachment in note.attachments:
                    aid = attachment.id
                    if aid not in attachments:
                        ext = mimetypes.guess_extension(attachment.mime) or ".bin"
                        path = f"attachments/file-{len(attachments) + 1:06d}{ext}"
                        try:
                            item = prepare_attachment_content(session, note.id, aid, allow_inline=False)
                            staged = SpooledTemporaryFile(max_size=8 * CHUNK, mode="w+b")
                            try:
                                with item.path.open("rb") as source:
                                    shutil.copyfileobj(source, staged, CHUNK)
                                if staged.tell() != attachment.size:
                                    raise OSError("attachment size changed")
                            except BaseException:
                                staged.close()
                                raise
                        except (AttachmentError, OSError):
                            warnings.append({"attachment_id": aid, "name": attachment.original_name, "reason": "附件缺失或读取失败"})
                            attachments[aid] = {"id": aid, "name": attachment.original_name, "path": None}
                        else:
                            with staged:
                                staged.seek(0)
                                with z.open(f"{ROOT}/{path}", "w", force_zip64=True) as target:
                                    shutil.copyfileobj(staged, target, CHUNK)
                            attachments[aid] = {"id": aid, "name": attachment.original_name, "path": path, "size": attachment.size, "sha256": attachment.sha256, "mime": attachment.mime}
                    entry = attachments[aid]
                    links.append(aid)
                body = f"# {note.title}\n\n{markdown(note.content_html)}\n"
                if links:
                    body += "\n## 附件\n\n"
                    for aid in links:
                        entry = attachments[aid]
                        if entry["path"]:
                            label = entry["name"].replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
                            body += f"- [{label}](../{entry['path']})\n"
                        else:
                            body += f"- {entry['name']}（导出失败）\n"
                z.writestr(f"{ROOT}/{note_path}", body.encode("utf-8"))
                metadata.append({"id": note.id, "title": note.title, "path": note_path,
                                 "tags": [{"id": t.id, "name": t.name} for t in note.tags],
                                 "created_at": note.created_at, "updated_at": note.updated_at,
                                 "category": note.category, "is_favorite": note.is_favorite,
                                 "is_trashed": note.is_trashed, "attachment_ids": links})
            summary = {"format_version": 1, "exported_at": utc_now_iso(), "note_count": len(notes),
                       "attachment_count": sum(a["path"] is not None for a in attachments.values()), "warnings": warnings}
            z.writestr(f"{ROOT}/manifest.json", json.dumps(summary, ensure_ascii=False, indent=2))
            z.writestr(f"{ROOT}/metadata/notes.json", json.dumps({"notes": metadata, "attachments": list(attachments.values())}, ensure_ascii=False, indent=2))
        archive.seek(0)
        return archive, summary
    except BaseException:
        archive.close()
        raise
