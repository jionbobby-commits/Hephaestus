/** Attachment naming, integrity and response helpers for the mobile DataPort. */
import {
  type Attachment,
  type AttachmentUploadInput,
  DataPortError,
  ValidationError,
} from "./contracts.ts";

export const DEFAULT_MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024;
export const MAX_ATTACHMENT_NAME_LENGTH = 255;
const MAX_STORED_NAME_LENGTH = 255;
const SNIFF_SIZE = 4096;

const SAFE_IMAGE_MIMES = new Set([
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
  "image/bmp",
]);
const SAFE_SERVED_MIMES = new Set([
  ...SAFE_IMAGE_MIMES,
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
]);
const OOXML: ReadonlyMap<string, { mime: string; kind: Attachment["kind"] }> = new Map([
  [".docx", { mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", kind: "document" }],
  [".xlsx", { mime: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", kind: "document" }],
  [".pptx", { mime: "application/vnd.openxmlformats-officedocument.presentationml.presentation", kind: "document" }],
]);
const RESERVED_NAME_RE = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$/i;

export interface PreparedAttachmentUpload {
  originalName: string;
  bytes: Uint8Array;
  size: number;
  sha256: string;
  mime: string;
  kind: Attachment["kind"];
  extension: string;
}

export interface SniffedAttachment {
  mime: string;
  kind: Attachment["kind"];
  extension: string;
}

export function humanAttachmentSize(limit: number): string {
  if (limit >= 1024 * 1024) return `${(limit / (1024 * 1024)).toFixed(1)} MB`;
  if (limit >= 1024) return `${(limit / 1024).toFixed(1)} KB`;
  return `${limit} 字节`;
}

export function validateAttachmentName(value: unknown): string {
  if (typeof value !== "string") throw new ValidationError("请选择要上传的文件。");
  const name = value.normalize("NFC").trim();
  if (!name || name === "." || name === "..") throw new ValidationError("附件文件名无效。");
  if (Array.from(name).length > MAX_ATTACHMENT_NAME_LENGTH) throw new ValidationError("附件文件名过长。");
  for (const char of name) {
    const code = char.codePointAt(0) as number;
    if (code < 32 || code === 127) throw new ValidationError("附件文件名包含控制字符。");
  }
  if (name.includes("/") || name.includes("\\") || name.includes(":")) {
    throw new ValidationError("附件文件名不能包含路径分隔符或冒号。");
  }
  if (name.endsWith(".") || name.endsWith(" ")) throw new ValidationError("附件文件名不能以点或空格结尾。");
  if (RESERVED_NAME_RE.test(name)) throw new ValidationError("附件文件名不能使用系统保留名称。");
  return name;
}

/**
 * Validate and canonicalise a stored_name from the V2 contract.
 *
 * The backend stores a relative POSIX path below the attachment root (which
 * may include subdirectories from imported data). Backslashes are accepted as
 * separators and canonicalised to "/"; absolute paths, drive/UNC paths, empty
 * or dot segments, control characters, ADS colons, trailing dots/spaces and
 * Windows reserved device names are rejected.
 */
export function validateStoredAttachmentName(value: unknown): string {
  const invalid = () => new DataPortError("附件存储名称无效。");
  if (typeof value !== "string") throw invalid();
  if (!value || value !== value.trim() || value.includes("\0")) throw invalid();
  const text = value.replace(/\\/g, "/");
  if (text.startsWith("/") || /^[A-Za-z]:/.test(text)) throw invalid();
  const parts: string[] = [];
  for (const part of text.split("/")) {
    if (!part || part === "." || part === "..") throw invalid();
    for (const char of part) {
      const code = char.codePointAt(0) as number;
      if (code < 32 || code === 127) throw invalid();
    }
    if (part.includes(":") || part.endsWith(".") || part.endsWith(" ")) throw invalid();
    if (RESERVED_NAME_RE.test(part)) throw invalid();
    parts.push(part);
  }
  const normalized = parts.join("/");
  if (Array.from(normalized).length > MAX_STORED_NAME_LENGTH) throw invalid();
  return normalized;
}

export async function readAttachmentBytes(data: unknown): Promise<Uint8Array> {
  if (data instanceof Uint8Array) return new Uint8Array(data);
  if (typeof Blob !== "undefined" && data instanceof Blob) {
    try {
      return new Uint8Array(await data.arrayBuffer());
    } catch {
      throw new DataPortError("无法读取待上传的附件数据。");
    }
  }
  throw new ValidationError("附件数据必须是 Uint8Array 或 Blob");
}

export async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const subtle = (globalThis as unknown as {
    crypto?: { subtle?: { digest(algorithm: string, data: Uint8Array): Promise<ArrayBuffer> } };
  }).crypto?.subtle;
  if (!subtle) throw new DataPortError("当前运行时缺少 WebCrypto，无法计算附件 SHA256。");
  let digest: ArrayBuffer;
  try {
    digest = await subtle.digest("SHA-256", bytes);
  } catch {
    throw new DataPortError("无法计算附件 SHA256。");
  }
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function startsWithBytes(head: Uint8Array, expected: number[]): boolean {
  if (head.length < expected.length) return false;
  return expected.every((byte, index) => head[index] === byte);
}

function bytesAt(head: Uint8Array, offset: number, expected: number[]): boolean {
  if (head.length < offset + expected.length) return false;
  return expected.every((byte, index) => head[offset + index] === byte);
}

function looksLikeText(head: Uint8Array): boolean {
  if (head.length === 0 || head.includes(0)) return false;
  try {
    const decoder = new TextDecoder("utf-8", { fatal: true });
    const text = decoder.decode(head, { stream: true });
    for (const char of text) {
      const code = char.codePointAt(0) as number;
      if (code < 32 && !"\t\n\r\f".includes(char)) return false;
    }
    return true;
  } catch {
    return false;
  }
}

export function sniffAttachment(head: Uint8Array, originalName: string): SniffedAttachment {
  if (startsWithBytes(head, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) {
    return { mime: "image/png", kind: "image", extension: ".png" };
  }
  if (startsWithBytes(head, [0xff, 0xd8, 0xff])) return { mime: "image/jpeg", kind: "image", extension: ".jpg" };
  if (startsWithBytes(head, [0x47, 0x49, 0x46, 0x38, 0x37, 0x61]) || startsWithBytes(head, [0x47, 0x49, 0x46, 0x38, 0x39, 0x61])) {
    return { mime: "image/gif", kind: "image", extension: ".gif" };
  }
  if (head.length >= 12 && startsWithBytes(head, [0x52, 0x49, 0x46, 0x46]) && bytesAt(head, 8, [0x57, 0x45, 0x42, 0x50])) {
    return { mime: "image/webp", kind: "image", extension: ".webp" };
  }
  if (head.length >= 14 && startsWithBytes(head, [0x42, 0x4d])) return { mime: "image/bmp", kind: "image", extension: ".bmp" };
  if (startsWithBytes(head, [0x25, 0x50, 0x44, 0x46, 0x2d])) return { mime: "application/pdf", kind: "document", extension: ".pdf" };
  if (head.length >= 12 && startsWithBytes(head, [0x52, 0x49, 0x46, 0x46]) && bytesAt(head, 8, [0x57, 0x41, 0x56, 0x45])) {
    return { mime: "audio/wav", kind: "audio", extension: ".wav" };
  }
  if (startsWithBytes(head, [0x4f, 0x67, 0x67, 0x53])) return { mime: "audio/ogg", kind: "audio", extension: ".ogg" };
  if (startsWithBytes(head, [0x66, 0x4c, 0x61, 0x43])) return { mime: "audio/flac", kind: "audio", extension: ".flac" };
  if (startsWithBytes(head, [0x49, 0x44, 0x33]) || (
    head.length >= 2 && head[0] === 0xff && (head[1] & 0xe0) === 0xe0 && (head[1] & 0x06) !== 0
  )) {
    return { mime: "audio/mpeg", kind: "audio", extension: ".mp3" };
  }
  if (head.length >= 12 && bytesAt(head, 4, [0x66, 0x74, 0x79, 0x70]) && (
    bytesAt(head, 8, [0x4d, 0x34, 0x41, 0x20]) || bytesAt(head, 8, [0x4d, 0x34, 0x42, 0x20])
  )) {
    return { mime: "audio/mp4", kind: "audio", extension: ".m4a" };
  }
  const lowerName = originalName.toLowerCase();
  const dot = lowerName.lastIndexOf(".");
  const suffix = dot > 0 ? lowerName.slice(dot) : "";
  const ooxml = OOXML.get(suffix);
  if (startsWithBytes(head, [0x50, 0x4b, 0x03, 0x04]) && ooxml) {
    return { mime: ooxml.mime, kind: ooxml.kind, extension: suffix };
  }
  if (looksLikeText(head)) {
    // HTML/SVG/JS are deliberately flattened to plain text and never inline.
    return { mime: "text/plain", kind: "document", extension: ".txt" };
  }
  return { mime: "application/octet-stream", kind: "other", extension: ".bin" };
}

export function safeAttachmentMediaType(mime: string): string {
  const normalized = String(mime ?? "").trim().toLowerCase();
  return SAFE_SERVED_MIMES.has(normalized) ? normalized : "application/octet-stream";
}

export function attachmentCanInline(attachment: Pick<Attachment, "kind" | "mime">): boolean {
  return attachment.kind === "image" && SAFE_IMAGE_MIMES.has(safeAttachmentMediaType(attachment.mime));
}

export function attachmentContentDisposition(filename: string, inline: boolean): string {
  let fallback = "";
  for (const char of filename) {
    const code = char.codePointAt(0) as number;
    fallback += code >= 32 && code < 127 && char !== '"' && char !== "\\" ? char : "_";
  }
  fallback = fallback.trim() || "attachment";
  const encoded = encodeURIComponent(filename).replace(/[!'()*]/g, (char) => (
    `%${char.charCodeAt(0).toString(16).toUpperCase()}`
  ));
  const disposition = inline ? "inline" : "attachment";
  return `${disposition}; filename="${fallback}"; filename*=UTF-8''${encoded}`;
}

export function attachmentResponseHeaders(filename: string, inline: boolean): Record<string, string> {
  return {
    "Content-Disposition": attachmentContentDisposition(filename, inline),
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
  };
}

export async function prepareAttachmentUpload(
  input: AttachmentUploadInput,
  maxBytes: number = DEFAULT_MAX_ATTACHMENT_BYTES,
): Promise<PreparedAttachmentUpload> {
  if (!input || typeof input !== "object") throw new ValidationError("请选择要上传的文件。");
  const originalName = validateAttachmentName(input.name);
  const limit = Number.isFinite(maxBytes) && maxBytes > 0 ? Math.trunc(maxBytes) : DEFAULT_MAX_ATTACHMENT_BYTES;
  if (typeof Blob !== "undefined" && input.data instanceof Blob && input.data.size > limit) {
    throw new ValidationError(`附件大小超过限制（最大 ${humanAttachmentSize(limit)}）。`);
  }
  const bytes = await readAttachmentBytes(input.data);
  if (bytes.byteLength > limit) {
    throw new ValidationError(`附件大小超过限制（最大 ${humanAttachmentSize(limit)}）。`);
  }
  const sha256 = await sha256Hex(bytes);
  const sniffed = sniffAttachment(bytes.subarray(0, SNIFF_SIZE), originalName);
  return { originalName, bytes, size: bytes.byteLength, sha256, ...sniffed };
}
