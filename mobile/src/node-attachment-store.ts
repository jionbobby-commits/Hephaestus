/** Node development adapter for attachment blobs; native shells provide their own store. */
import { randomUUID } from "node:crypto";
import { lstat, mkdir, open, readFile, rename, unlink } from "node:fs/promises";
import { dirname, isAbsolute, relative, resolve, sep } from "node:path";
import { type AttachmentBlobStore, DataPortError } from "./contracts.ts";
import { validateStoredAttachmentName } from "./attachment-format.ts";

function fsErrorCode(error: unknown): string | undefined {
  if (typeof error === "object" && error !== null && "code" in error) {
    const code = (error as { code?: unknown }).code;
    return typeof code === "string" ? code : undefined;
  }
  return undefined;
}

/**
 * Local filesystem blob store used by the Node mobile tests and development
 * runtime.  It writes uploads to a temporary sibling, fsyncs and renames them
 * into place; reads and removals accept canonical relative POSIX stored names
 * (including imported subdirectories) and keep them inside the configured
 * root without following symbolic links.  A Capacitor/native shell must
 * implement the same AttachmentBlobStore contract with its own sandboxed
 * storage.
 */
export class NodeAttachmentStore implements AttachmentBlobStore {
  private readonly root: string;

  constructor(root: string) {
    if (typeof root !== "string" || !root.trim()) throw new DataPortError("附件目录不能为空。");
    this.root = resolve(root);
  }

  private target(storedName: string): string {
    const safe = validateStoredAttachmentName(storedName);
    const target = resolve(this.root, safe);
    const rel = relative(this.root, target);
    if (!rel || rel.startsWith("..") || isAbsolute(rel)) {
      throw new DataPortError("附件存储名称无效。");
    }
    return target;
  }

  private async assertNoSymlinkPath(target: string): Promise<void> {
    const rel = relative(this.root, target);
    if (!rel || rel.startsWith("..") || isAbsolute(rel)) {
      throw new DataPortError("附件存储名称无效。");
    }
    const parts = rel.split(sep);
    let current = this.root;
    for (let index = -1; index < parts.length; index += 1) {
      if (index >= 0) current = resolve(current, parts[index]);
      try {
        const info = await lstat(current);
        if (info.isSymbolicLink()) throw new DataPortError("附件路径包含符号链接。");
      } catch (error) {
        if (error instanceof DataPortError) throw error;
        if (fsErrorCode(error) === "ENOENT") return;
        throw new DataPortError("无法检查附件目录。");
      }
    }
  }

  async write(storedName: string, bytes: Uint8Array): Promise<void> {
    const target = this.target(storedName);
    const temp = `${target}.upload-${randomUUID()}.tmp`;
    let handle: Awaited<ReturnType<typeof open>> | undefined;
    try {
      await this.assertNoSymlinkPath(target);
      await mkdir(dirname(target), { recursive: true });
      await this.assertNoSymlinkPath(target);
      handle = await open(temp, "wx");
      await handle.writeFile(bytes);
      await handle.sync();
      await handle.close();
      handle = undefined;
      await rename(temp, target);
    } catch (error) {
      if (handle) {
        try { await handle.close(); } catch { /* preserve the original failure */ }
      }
      try { await unlink(temp); } catch { /* temp may not exist */ }
      if (error instanceof DataPortError) throw error;
      throw new DataPortError("附件写入失败，请检查磁盘空间或附件目录权限。");
    }
  }

  async read(storedName: string): Promise<Uint8Array> {
    const target = this.target(storedName);
    try {
      await this.assertNoSymlinkPath(target);
      return new Uint8Array(await readFile(target));
    } catch (error) {
      if (error instanceof DataPortError) throw error;
      if (fsErrorCode(error) === "ENOENT") {
        throw new DataPortError("附件文件不存在或已被移动。");
      }
      throw new DataPortError("无法读取附件文件。");
    }
  }

  async remove(storedName: string): Promise<void> {
    const target = this.target(storedName);
    try {
      await this.assertNoSymlinkPath(target);
      await unlink(target);
    } catch (error) {
      if (error instanceof DataPortError) throw error;
      if (fsErrorCode(error) === "ENOENT") return;
      throw new DataPortError("无法删除附件文件，请检查附件目录权限。");
    }
  }
}
