'use strict';
/* Hephaestus — local-first notes. Modules: Icons, Store, Md, UI, Editor, App */
(() => {
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const uid = () => Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-4);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pad = n => String(n).padStart(2, '0');

/* ===================== Icons (Lucide paths, inlined so it works offline) ===================== */
const Icons = (() => {
  const P = {
    sprout: '<path d="M7 20h10"/><path d="M10 20c5.5-2.5.8-6.4 3-10"/><path d="M9.5 9.4c1.1.8 1.8 2.2 2.3 3.7-2 .4-3.5.4-4.8-.3-1.2-.6-2.3-1.9-3-4.2 2.8-.5 4.4 0 5.5.8z"/><path d="M14.1 6a7 7 0 0 0-1.1 4c1.9-.1 3.3-.6 4.3-1.4 1-1 1.6-2.3 1.7-4.6-2.7.1-4 1-4.9 2z"/>',
    home: '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/>',
    settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/>',
    bold: '<path d="M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8"/>',
    italic: '<line x1="19" x2="10" y1="4" y2="4"/><line x1="14" x2="5" y1="20" y2="20"/><line x1="15" x2="9" y1="4" y2="20"/>',
    underline: '<path d="M6 4v6a6 6 0 0 0 12 0V4"/><line x1="4" x2="20" y1="20" y2="20"/>',
    strike: '<path d="M16 4H9a3 3 0 0 0-2.83 4"/><path d="M14 12a4 4 0 0 1 0 8H6"/><line x1="4" x2="20" y1="12" y2="12"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    image: '<rect width="18" height="18" x="3" y="3" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
    table: '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18M3 15h18"/>',
    'list-ordered': '<path d="M10 12h11M10 18h11M10 6h11M4 10h2M4 6h1v4M6 18H4c0-1 2-2 2-3s-1-1.5-2-1"/>',
    'check-square': '<path d="m9 11 3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    undo: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
    redo: '<path d="M21 7v6h-6"/><path d="M3 17a9 9 0 0 1 9-9 9 9 0 0 1 6 2.3l3 2.7"/>',
    maximize: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    minimize: '<path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3"/>',
    'file-text': '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4M10 9H8M16 13H8M16 17H8"/>',
    'chevron-down': '<path d="m6 9 6 6 6-6"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    'rotate-ccw': '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    tag: '<path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".5" fill="currentColor"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    'arrow-left': '<path d="m12 19-7-7 7-7M19 12H5"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    paperclip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
    music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
  };
  const svg = (n, s = 18) => `<svg class="ic" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ''}</svg>`;
  const hydrate = (root = document) => $$('[data-icon]', root).forEach(el => { el.innerHTML = svg(el.dataset.icon, +el.dataset.size || 18); });
  return { svg, hydrate };
})();
const ic = Icons.svg;

const Store = (() => {
  const KEY = 'hephaestus.v1', QUOTA = 5 * 1024 * 1024;
  const day = 864e5;
  const seed = () => {
    const now = Date.now(), t = { study: uid(), work: uid(), life: uid(), other: uid() };
    const mk = (title, html, tags, ago, extra = {}) => ({ id: uid(), title, html, tags, fav: false, trashed: false, created: now - ago, updated: now - ago, ...extra });
    return {
      tags: [{ id: t.study, name: '学习', color: '#f5a524' }, { id: t.work, name: '工作', color: '#7c83e6' }, { id: t.life, name: '生活', color: '#f2c230' }, { id: t.other, name: '其他', color: '#8b8f94' }],
      notes: [
        mk('欢迎使用赫淮斯托斯', '<h2>开始记录</h2><p>这是你的第一个笔记。试试下面的功能：</p><ul class="todo"><li><input type="checkbox" checked>&nbsp;新建一篇笔记（Ctrl + N 或 Alt + N）</li><li><input type="checkbox">&nbsp;给笔记添加标签</li><li><input type="checkbox">&nbsp;用 Markdown 快捷输入：行首输入 <code>#</code> 加空格变标题</li></ul><p>所有内容保存在浏览器本地，刷新不会丢失。</p>', [t.study], 60e3, { fav: true }),
        mk('学习计划', '<h2>本周计划</h2><p>Python 是未来的核心技能，每天保持练习。</p><ol><li>语法基础与数据结构</li><li>文件与异常处理</li><li>小项目实践</li></ol>', [t.study], 3 * 36e5),
        mk('项目想法', '<p>一个有趣的项目想法：做一个本地优先的记事本，支持标签与全文搜索。</p>', [t.work], day + 36e5, { fav: true }),
        mk('生活随笔', '<p>一些日常的思考，记录下来，慢慢整理。</p>', [t.life], 3 * day),
        mk('工作备忘', '<p>下周需要完成的任务：整理需求、同步进度。</p>', [t.work], 4 * day),
        mk('读书笔记', '<p>《人类简史》读书笔记：认知革命、农业革命与科学革命。</p>', [t.other], 6 * day),
        mk('旧草稿', '<p>这篇笔记在回收站中，可以恢复。</p>', [], 9 * day, { trashed: true }),
      ],
      ui: { theme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light', layout: 'list', sort: 'updated' },
    };
  };

  const defaults = { theme: 'light', layout: 'list', sort: 'updated' };
  const readCache = () => {
    try { return normalize(JSON.parse(localStorage.getItem(KEY))); } catch { return null; }
  };
  const normalize = raw => {
    if (!raw || !Array.isArray(raw.notes) || !Array.isArray(raw.tags)) return null;
    return {
      notes: raw.notes.map(note => ({
        ...note,
        tags: Array.isArray(note.tags) ? [...note.tags] : [],
        fav: Boolean(note.fav), trashed: Boolean(note.trashed),
        created: Number(note.created) || Date.now(), updated: Number(note.updated) || Date.now(),
      })),
      tags: raw.tags.map(tag => ({ ...tag, name: String(tag.name || ''), color: tag.color || '#8b8f94' })),
      ui: { ...defaults, ...(raw.ui && typeof raw.ui === 'object' ? raw.ui : {}) },
    };
  };
  const data = readCache() || seed();
  let port = null, mode = 'legacy', adapter = 'legacy', status = null, initialized = false;
  let saving = false, dirty = false, lastError = null, conflict = null, blocked = false;
  let legacyTimer = null, legacyRunning = false, legacyResync = false, legacyRecovery = false;
  let reconcileRunning = false, resync = false;
  let statusHandler = null, conflictHandler = null;
  let idleResolvers = [];
  let baselineNotes = new Map(), baselineTags = new Map(), baselineUi = '';

  const tagName = id => (data.tags.find(tag => tag.id === id) || {}).name || String(id);
  const canonical = note => JSON.stringify({
    title: String((note && note.title) || '').trim() || '无标题笔记',
    html: String((note && note.html) || ''),
    tags: Array.isArray(note && note.tags) ? note.tags.map(tagName).sort() : [],
    category: String((note && note.category) || ''),
    fav: Boolean(note && note.fav), trashed: Boolean(note && note.trashed),
  });
  const descriptor = note => ({ serial: canonical(note), revision: Number(note.revision) || 0, fav: Boolean(note && note.fav), trashed: Boolean(note && note.trashed) });
  const recoveryBaseline = new Map(data.notes.map(note => [note.id, canonical(note)]));
  const uiKey = ui => JSON.stringify({ theme: ui.theme, layout: ui.layout, sort: ui.sort });
  const resetBaseline = () => {
    baselineNotes = new Map(data.notes.map(note => [note.id, descriptor(note)]));
    baselineTags = new Map(data.tags.map(tag => [tag.id, { name: tag.name, color: tag.color }]));
    baselineUi = uiKey(data.ui);
  };
  const modeLabel = () => mode === 'unknown' ? '服务未连接 · 本地缓存'
    : mode === 'v2_ready' ? (blocked ? 'V2 · 服务未连接' : 'V2 数据')
      : mode === 'migration_pending' ? '迁移待定 · 旧版兼容'
      : mode === 'migration_failed' ? '迁移失败 · 旧版兼容' : '旧版快照';
  const label = () => conflict ? '版本冲突，请选择保留内容'
    : lastError ? '保存失败，内容已保存在本地'
      : blocked ? '服务未连接，修改已保存在本地'
        : saving ? '保存中…' : dirty ? '等待保存…' : '已保存';
  const notify = () => {
    if (statusHandler) statusHandler({
      mode, modeLabel: modeLabel(), adapter, saving, dirty, error: lastError,
      conflict, blocked, label: label(), diagnostics: port ? port.diagnostics : [],
    });
  };
  const finishIdle = () => {
    if (saving || legacyTimer || reconcileRunning || legacyRunning) return;
    const waiters = idleResolvers; idleResolvers = [];
    waiters.forEach(resolve => resolve());
  };
  const waitForIdle = () => {
    if (!saving && !legacyTimer && !reconcileRunning && !legacyRunning) return Promise.resolve();
    return new Promise(resolve => idleResolvers.push(resolve));
  };
  const cache = () => {
    try { localStorage.setItem(KEY, JSON.stringify(data)); return true; } catch { return false; }
  };

  const JOURNAL = 'hephaestus.v2.pending';
  const readJournal = () => {
    try {
      const raw = JSON.parse(localStorage.getItem(JOURNAL));
      if (!raw || raw.version !== 1 || !Array.isArray(raw.notes) || !Array.isArray(raw.tags)) return null;
      const base = raw.base && typeof raw.base === 'object' ? raw.base : {};
      return { ...raw, base };
    } catch { return null; }
  };
  const writeJournal = () => {
    if (adapter !== 'v2' || !initialized) return;
    try {
      const base = {};
      baselineNotes.forEach((value, id) => { base[id] = { serial: value.serial, revision: value.revision, fav: value.fav, trashed: value.trashed }; });
      const baseTags = {};
      baselineTags.forEach((value, id) => { baseTags[id] = { name: value.name, color: value.color }; });
      localStorage.setItem(JOURNAL, JSON.stringify({ version: 1, savedAt: Date.now(), notes: data.notes, tags: data.tags, ui: data.ui, base, baseTags }));
    } catch { /* localStorage full: cache() already reports the quota failure */ }
  };
  const saveRecoveryJournal = () => {
    // 页面已可编辑但数据模式尚未确认（状态接口失败/超时）时，先把当前内容
    // 写入恢复日志；下次成功初始化再合并，避免刷新时被服务器快照覆盖。
    try {
      const existing = readJournal();
      const changed = data.notes.filter(note => !recoveryBaseline.has(note.id) || recoveryBaseline.get(note.id) !== canonical(note));
      if (!changed.length && !existing) return;
      const notesById = new Map(((existing && existing.notes) || []).map(note => [note.id, note]));
      changed.forEach(note => notesById.set(note.id, note));
      localStorage.setItem(JOURNAL, JSON.stringify({
        version: 1, savedAt: Date.now(), reason: 'init_failed',
        notes: [...notesById.values()], tags: data.tags, ui: data.ui,
        base: (existing && existing.base) || {}, baseTags: (existing && existing.baseTags) || {},
      }));
    } catch { /* localStorage full: cache() already reports the quota failure */ }
  };
  const clearJournal = () => { try { localStorage.removeItem(JOURNAL); } catch { /* ignore */ } };
  const mergeJournal = journal => {
    if (!journal) return false;
    const pending = normalize(journal);
    if (!pending) return false;
    const base = journal.base || {};
    const pendingTagById = new Map(pending.tags.map(tag => [tag.id, tag]));
    for (const note of pending.notes) {
      note.tags = (note.tags || []).map(id => {
        if (data.tags.some(tag => tag.id === id)) return id;
        const name = (pendingTagById.get(id) || {}).name;
        const match = name && data.tags.find(tag => tag.name === name);
        return match ? match.id : id;
      });
    }
    const knownPendingTagIds = new Set(pending.tags.map(tag => tag.id));
    const pendingTagNames = new Set(pending.tags.map(tag => tag.name));
    const mergedTags = [...data.tags];
    for (const tag of pending.tags) {
      let local = mergedTags.find(item => item.id === tag.id) || mergedTags.find(item => item.name === tag.name);
      if (local) { local.name = tag.name; local.color = tag.color; }
      else mergedTags.push({ ...tag });
    }
    const baseTags = journal.baseTags && typeof journal.baseTags === 'object' ? journal.baseTags : {};
    const staleTagIds = new Set(Object.keys(baseTags).filter(id => {
      if (knownPendingTagIds.has(id)) return false;
      const baselineTag = baseTags[id] || {};
      return !pendingTagNames.has(baselineTag.name);
    }));
    data.tags = mergedTags.filter(tag => !staleTagIds.has(tag.id));
    const merged = [];
    const pendingById = new Map(pending.notes.map(note => [note.id, note]));
    let conflictFound = false;
    for (const note of data.notes) {
      const local = pendingById.get(note.id);
      if (!local) {
        if (base[note.id] && base[note.id].serial === canonical(note)) continue; // deleted locally; baseline stays so reconcile deletes it
        merged.push(note);
        if (base[note.id]) conflictFound = true; // both sides changed / deletion conflict
        continue;
      }
      const same = canonical(note) === canonical(local);
      if (same) { pendingById.delete(note.id); merged.push(note); continue; }
      if (!base[note.id]) {
        // 本地缓存里有同 id 的服务器笔记，却没有可比较的基线（例如 V2 读取
        // 失败期间的编辑），不能静默覆盖服务器，交给用户明确选择。
        merged.push({ ...local, id: note.id, revision: note.revision });
        pendingById.delete(note.id);
        conflictFound = true;
        continue;
      }
      if (base[note.id].serial === canonical(note)) {
        merged.push({ ...local, id: note.id, revision: note.revision });
      } else {
        merged.push({ ...local, id: note.id, revision: note.revision });
        conflictFound = true;
      }
      pendingById.delete(note.id);
    }
    for (const local of pendingById.values()) {
      if (base[local.id]) conflictFound = true; // server missing but it was a server note
      merged.push(local);
    }
    data.notes = merged;
    if (journal.ui && typeof journal.ui === 'object') data.ui = { ...data.ui, ...journal.ui };
    if (conflictFound) conflict = { message: '本地待同步修改与服务器版本不一致，需要选择保留内容' };
    return true;
  };

  const mergeLegacyRecovery = journal => {
    // 旧版只有整份快照、没有 revision：恢复日志代表用户最后一次本地编辑，
    // 同一 id 以本地内容为准（last-write-wins），只新增不删除服务器笔记。
    const pending = normalize(journal);
    if (!pending) return false;
    const tagIdMap = new Map();
    const mergedTags = [...data.tags];
    for (const tag of pending.tags) {
      let existing = mergedTags.find(item => item.id === tag.id) || mergedTags.find(item => item.name === tag.name);
      if (existing) {
        existing.name = tag.name; existing.color = tag.color;
        tagIdMap.set(tag.id, existing.id);
      } else {
        mergedTags.push({ ...tag });
        tagIdMap.set(tag.id, tag.id);
      }
    }
    data.tags = mergedTags;
    const pendingById = new Map(pending.notes.map(note => [note.id, {
      ...note,
      tags: (note.tags || []).map(id => tagIdMap.get(id) || id),
    }]));
    const merged = [];
    for (const note of data.notes) {
      const local = pendingById.get(note.id);
      if (!local) { merged.push(note); continue; }
      pendingById.delete(note.id);
      merged.push({ ...local, id: note.id, revision: note.revision || local.revision });
    }
    for (const local of pendingById.values()) merged.push(local);
    data.notes = merged;
    if (journal.ui && typeof journal.ui === 'object') data.ui = { ...data.ui, ...journal.ui };
    return true;
  };

  const adopt = snapshot => {
    const next = normalize(snapshot);
    if (!next) return false;
    data.notes = next.notes; data.tags = next.tags; data.ui = next.ui;
    resetBaseline();
    return true;
  };

  const replaceTagId = (oldId, newId) => {
    if (!oldId || !newId || oldId === newId) return;
    const tag = data.tags.find(item => item.id === oldId);
    const existing = data.tags.find(item => item.id === newId);
    if (tag) {
      if (existing) data.tags.splice(data.tags.indexOf(tag), 1);
      else tag.id = newId;
    }
    data.notes.forEach(note => {
      if (Array.isArray(note.tags)) note.tags = [...new Set(note.tags.map(id => id === oldId ? newId : id))];
    });
  };

  const adoptTags = remoteTags => {
    (Array.isArray(remoteTags) ? remoteTags : []).forEach(remote => {
      if (!remote || !remote.id) return;
      let local = data.tags.find(tag => tag.id === remote.id) || data.tags.find(tag => tag.name === remote.name);
      if (!local) {
        data.tags.push({ id: remote.id, name: remote.name, color: remote.color || '#8b8f94' });
        return;
      }
      if (local.id !== remote.id) replaceTagId(local.id, remote.id);
      local.name = remote.name; local.color = remote.color || local.color;
    });
  };

  const applyRemoteNote = (note, remote, target) => {
    adoptTags(remote.tagObjects);
    const oldId = note.id;
    if (remote.id && remote.id !== oldId) {
      note.id = remote.id;
      if (typeof state !== 'undefined' && state.sel === oldId) state.sel = remote.id;
    }
    note.revision = Number(remote.revision) || 1;
    if (canonical(note) === target) {
      if (String(note.title || '').trim()) note.title = remote.title;
      else note.title = '';
      note.html = remote.html || '';
      note.tags = Array.isArray(remote.tags) ? [...remote.tags] : [];
      note.category = remote.category || '';
      note.fav = Boolean(remote.fav); note.trashed = Boolean(remote.trashed);
      note.created = remote.created; note.updated = remote.updated;
      note.attachments = Array.isArray(remote.attachments) ? remote.attachments : [];
    } else {
      resync = true;
    }
    baselineNotes.delete(oldId);
    baselineNotes.set(note.id, descriptor(remote));
  };

  const applyRemoteMeta = (note, remote) => {
    adoptTags(remote.tagObjects);
    const oldId = note.id;
    if (remote.id && remote.id !== oldId) {
      note.id = remote.id;
      if (typeof state !== 'undefined' && state.sel === oldId) state.sel = remote.id;
    }
    note.revision = Number(remote.revision) || note.revision || 1;
    note.fav = Boolean(remote.fav); note.trashed = Boolean(remote.trashed);
    if (canonical(note) === canonical(remote)) {
      note.updated = remote.updated;
      if (!String(note.title || '').trim()) note.title = '';
    }
    baselineNotes.delete(oldId);
    baselineNotes.set(note.id, descriptor(remote));
  };

  const applyServerFull = (note, remote) => {
    adoptTags(remote.tagObjects);
    const oldId = note.id, oldSel = typeof state !== 'undefined' ? state.sel : null;
    note.id = remote.id || note.id; note.title = remote.title || '';
    note.html = remote.html || ''; note.tags = Array.isArray(remote.tags) ? [...remote.tags] : [];
    note.category = remote.category || ''; note.fav = Boolean(remote.fav); note.trashed = Boolean(remote.trashed);
    note.created = remote.created; note.updated = remote.updated;
    note.revision = Number(remote.revision) || 1;
    note.attachments = Array.isArray(remote.attachments) ? remote.attachments : [];
    if (oldSel === oldId && typeof state !== 'undefined') state.sel = note.id;
    baselineNotes.delete(oldId);
    baselineNotes.set(note.id, descriptor(remote));
  };

  const syncTags = async () => {
    const remote = await port.fetchTags();
    const remoteById = new Map(remote.map(tag => [tag.id, tag]));
    const remoteByName = new Map(remote.map(tag => [tag.name, tag]));
    const known = new Set(baselineTags.keys());
    for (const local of [...data.tags]) {
      let match = remoteById.get(local.id) || remoteByName.get(local.name);
      if (!match) {
        const created = await port.createTag(local);
        replaceTagId(local.id, created.id);
        local.id = created.id; local.name = created.name; local.color = created.color;
        baselineTags.set(created.id, { name: created.name, color: created.color });
        continue;
      }
      if (match.id !== local.id) replaceTagId(local.id, match.id);
      local.id = match.id;
      if (match.name !== local.name || match.color !== local.color) {
        const updated = await port.updateTag({ id: match.id, name: local.name, color: local.color });
        local.name = updated.name; local.color = updated.color;
      } else {
        local.name = match.name; local.color = match.color;
      }
      baselineTags.set(match.id, { name: local.name, color: local.color });
    }
    const localIds = new Set(data.tags.map(tag => tag.id));
    for (const remoteTag of remote) {
      if (known.has(remoteTag.id) && !localIds.has(remoteTag.id)) {
        await port.deleteTag(remoteTag.id);
        baselineTags.delete(remoteTag.id);
      }
    }
  };

  const createRemoteNote = async note => {
    const target = canonical(note);
    const wantTrashed = Boolean(note.trashed), wantFav = Boolean(note.fav);
    const remote = await port.createNote(note, data.tags);
    if (!data.notes.includes(note)) {
      try { await port.remove(remote); } catch (error) { if (!error || error.status !== 404) throw error; }
      baselineNotes.delete(remote.id);
      return;
    }
    applyRemoteNote(note, remote, target);
    if (wantFav) {
      const favorite = await port.setFavorite({ ...note, fav: true });
      applyRemoteMeta(note, favorite);
    }
    if (wantTrashed) {
      note.trashed = true;
      await port.trash(note);
      const trashed = await port.getNote(note.id);
      applyRemoteMeta(note, trashed);
    }
  };

  const resolveConflict = async (note, error) => {
    const server = await port.getNote(note.id);
    let choice = 'later';
    if (conflictHandler) {
      try { choice = await conflictHandler(note, server, error); } catch { choice = 'later'; }
    }
    if (choice === 'server') { applyServerFull(note, server); return true; }
    if (choice === 'mine') {
      note.revision = Number(server.revision) || 1;
      const target = canonical(note);
      const remote = await port.updateNote(note, data.tags);
      applyRemoteNote(note, remote, target);
      return true;
    }
    conflict = { noteId: note.id, serverRevision: server.revision, message: error.message };
    return false;
  };

  const reconcileV2 = async () => {
    await syncTags();
    const localIds = new Set(data.notes.map(note => note.id));
    for (const id of [...baselineNotes.keys()]) {
      if (localIds.has(id)) continue;
      try { await port.remove({ id }); } catch (error) { if (!error || error.status !== 404) throw error; }
      baselineNotes.delete(id);
    }
    for (const note of [...data.notes]) {
      let base = baselineNotes.get(note.id);
      if (!base) { await createRemoteNote(note); base = baselineNotes.get(note.id); }
      if (!data.notes.includes(note)) continue;
      if (!base) continue;
      if (Boolean(note.trashed) !== Boolean(base.trashed)) {
        if (note.trashed) {
          await port.trash(note);
          const trashed = await port.getNote(note.id);
          applyRemoteMeta(note, trashed);
        } else {
          const restored = await port.restore(note);
          applyRemoteMeta(note, restored);
        }
        base = baselineNotes.get(note.id);
      }
      const current = baselineNotes.get(note.id);
      if (!current) continue;
      if (Boolean(note.fav) !== Boolean(current.fav)) {
        const favorite = await port.setFavorite(note);
        applyRemoteMeta(note, favorite);
      }
      const latest = baselineNotes.get(note.id);
      if (!latest) continue;
      if (canonical(note) !== latest.serial) {
        const target = canonical(note);
        try {
          const remote = await port.updateNote(note, data.tags);
          applyRemoteNote(note, remote, target);
        } catch (error) {
          if (error && error.name === 'ConflictError') {
            const resolved = await resolveConflict(note, error);
            if (!resolved) throw error;
          } else throw error;
        }
      }
    }
    const currentUi = uiKey(data.ui);
    if (currentUi !== baselineUi) {
      const saved = await port.saveSettings(data.ui);
      data.ui = { ...data.ui, ...saved };
      baselineUi = uiKey(data.ui);
    }
  };

  const runReconcile = async () => {
    if (reconcileRunning) return;
    reconcileRunning = true; saving = true; lastError = null; notify();
    try {
      do { resync = false; await reconcileV2(); } while (resync);
      dirty = false; conflict = null; blocked = false; clearJournal();
    } catch (error) {
      lastError = error;
      if (error && error.name === 'ConflictError') conflict = conflict || { message: error.message };
    } finally {
      reconcileRunning = false;
      if (resync && !lastError) runReconcile();
      else { saving = false; notify(); finishIdle(); }
    }
  };

  const saveLegacy = async () => {
    if (legacyRunning) { legacyResync = true; return; }
    legacyRunning = true; saving = true; notify();
    try {
      await port.saveLegacy(data);
      dirty = false; lastError = null; blocked = false;
      if (legacyRecovery) { legacyRecovery = false; clearJournal(); }
    } catch (error) {
      lastError = error;
    } finally {
      legacyRunning = false;
      if (legacyResync) { legacyResync = false; saveLegacy(); }
      else { saving = false; notify(); finishIdle(); }
    }
  };

  const save = () => {
    const ok = cache();
    dirty = true;
    if (!initialized) { saveRecoveryJournal(); notify(); return ok; }
    if (adapter === 'v2') {
      writeJournal();
      if (blocked) { lastError = lastError || new Error('V2 服务未连接，修改已保存在本地'); notify(); return ok; }
      resync = true; saving = true; notify(); runReconcile();
      return ok;
    }
    saving = true; notify();
    clearTimeout(legacyTimer);
    legacyTimer = setTimeout(() => { legacyTimer = null; saveLegacy(); }, 350);
    return ok;
  };

  const flush = () => {
    if (!initialized) { saveRecoveryJournal(); notify(); return; }
    clearTimeout(legacyTimer); legacyTimer = null;
    if (adapter === 'v2') {
      writeJournal();
      if (blocked) { lastError = lastError || new Error('V2 服务未连接，修改已保存在本地'); notify(); return; }
      resync = true; saving = true; notify(); runReconcile();
      return;
    }
    saveLegacy();
  };

  let initPromise = null;
  let pendingMerge = false;
  const init = () => {
    if (initPromise) return initPromise;
    initPromise = (async () => {
      port = HephaestusDataPort.createDataPort({});
      const opened = await port.open();
      mode = opened.mode; status = port.status; adapter = opened.adapter;
      const journal = readJournal();
      if (opened.snapshot) {
        adopt(opened.snapshot);
        if (journal) {
          if (adapter === 'v2') pendingMerge = mergeJournal(journal);
          else if (journal.reason === 'init_failed') { pendingMerge = mergeLegacyRecovery(journal); legacyRecovery = true; }
        }
      } else if (adapter === 'v2') {
        blocked = true;
        lastError = opened.error || new Error('V2 数据读取失败');
      } else if (opened.error) {
        lastError = opened.error;
      } else if (mode === 'legacy') {
        if (journal && journal.reason === 'init_failed') legacyRecovery = true;
        try { await port.saveLegacy(data); } catch (error) { lastError = error; }
      }
      initialized = true; saving = false; dirty = pendingMerge;
      cache(); notify();
      if (pendingMerge && !conflict) {
        if (adapter === 'v2') runReconcile();
        else saveLegacy();
      }
      return opened;
    })().catch(error => {
      mode = 'unknown';
      lastError = error;
      saving = false;
      notify();
      throw error;
    });
    return initPromise;
  };

  const subscribe = handler => { statusHandler = handler; notify(); };
  const setConflictHandler = handler => { conflictHandler = handler; };
  const retry = async () => {
    if (!port) return;
    if (!initialized) {
      try {
        const opened = await port.open();
        mode = opened.mode; status = port.status; adapter = opened.adapter;
        const journal = readJournal();
        if (opened.snapshot) {
          adopt(opened.snapshot);
          let merged = false;
          if (journal) {
            if (adapter === 'v2') merged = mergeJournal(journal);
            else if (journal.reason === 'init_failed') { merged = mergeLegacyRecovery(journal); legacyRecovery = true; }
          }
          blocked = false; lastError = null; initialized = true; dirty = merged;
          cache(); notify();
          if (merged && !conflict) {
            if (adapter === 'v2') runReconcile();
            else saveLegacy();
          }
        } else if (adapter === 'v2') {
          blocked = true;
          lastError = opened.error || new Error('V2 数据读取失败');
          initialized = true; notify();
        } else if (opened.error) {
          initialized = true; lastError = opened.error; notify();
        } else {
          initialized = true; lastError = null; dirty = false;
          if (journal && journal.reason === 'init_failed') legacyRecovery = true;
          if (mode === 'legacy') { try { await port.saveLegacy(data); } catch (error) { lastError = error; } }
          cache(); notify();
        }
      } catch (error) {
        mode = 'unknown'; lastError = error; notify();
      }
      return;
    }
    if (adapter !== 'v2') { blocked = false; lastError = null; save(); return; }
    const opened = await port.open();
    mode = opened.mode; status = port.status; adapter = opened.adapter;
    if (opened.mode === 'v2_ready') {
      if (!opened.snapshot) {
        blocked = true;
        lastError = opened.error || new Error('V2 数据读取失败');
        initialized = true; notify();
        return;
      }
      adopt(opened.snapshot);
      const journal = readJournal();
      const merged = journal ? mergeJournal(journal) : false;
      blocked = false; lastError = null; initialized = true; dirty = merged;
      cache(); notify();
      if (merged && !conflict) runReconcile();
      return;
    }
    if (opened.snapshot) adopt(opened.snapshot);
    blocked = false; lastError = opened.error || null; initialized = true; dirty = false;
    cache(); notify();
  };
  return {
    get data() { return data; }, init, save, flush, retry, size: () => (localStorage.getItem(KEY) || '').length * 2,
    QUOTA, day, subscribe, setConflictHandler, waitForIdle,
    get mode() { return mode; }, get modeLabel() { return modeLabel(); }, get adapter() { return adapter; },
    get status() { return status; }, get saving() { return saving; }, get label() { return label(); },
    get port() { return port; },
    get diagnostics() { return port ? port.diagnostics : []; }, get lastError() { return lastError; },
    get conflict() { return conflict; },
  };
})();
if (typeof window !== 'undefined') window.HephaestusStore = Store;

/* ===================== Markdown conversion ===================== */
const Md = (() => {
  const inline = n => {
    if (n.nodeType === 3) return n.textContent.replace(/\u00a0/g, ' ');
    if (n.nodeType !== 1) return '';
    const c = [...n.childNodes].map(inline).join('');
    switch (n.tagName) {
      case 'B': case 'STRONG': return c.trim() ? `**${c}**` : c;
      case 'I': case 'EM': return c.trim() ? `*${c}*` : c;
      case 'S': case 'STRIKE': case 'DEL': return `~~${c}~~`;
      case 'A': return `[${c}](${n.getAttribute('href') || ''})`;
      case 'IMG': return `![](${n.getAttribute('src')})`;
      case 'BR': return '\n';
      case 'CODE': return '`' + c + '`';
      case 'INPUT': return n.checked ? '[x] ' : '[ ] ';
      default: return c;
    }
  };
  const blocks = root => {
    const out = [];
    root.childNodes.forEach(n => {
      if (n.nodeType === 3) { const t = n.textContent.trim(); if (t) out.push(t); return; }
      if (n.nodeType !== 1) return;
      const t = n.tagName;
      if (/^H[1-6]$/.test(t)) out.push('#'.repeat(+t[1]) + ' ' + inline(n).trim());
      else if (t === 'UL' || t === 'OL') out.push([...n.children].map((li, i) => (t === 'OL' ? `${i + 1}. ` : '- ') + inline(li).trim()).join('\n'));
      else if (t === 'BLOCKQUOTE') out.push(inline(n).trim().split('\n').map(l => '> ' + l).join('\n'));
      else if (t === 'HR') out.push('---');
      else if (t === 'PRE') out.push('```\n' + n.textContent + '\n```');
      else if (t === 'TABLE') {
        const rows = $$('tr', n).map(tr => [...tr.children].map(td => inline(td).trim().replace(/\|/g, '\\|').replace(/\n/g, ' ')));
        if (rows.length) out.push([rows[0], rows[0].map(() => '---'), ...rows.slice(1)].map(r => '| ' + r.join(' | ') + ' |').join('\n'));
      } else if (t === 'DIV' && n.querySelector('p,div,ul,ol,h1,h2,h3,table')) out.push(blocks(n));
      else { const s = inline(n).trim(); if (s) out.push(s); }
    });
    return out.join('\n\n');
  };
  const toMd = html => { const d = document.createElement('div'); d.innerHTML = html; return blocks(d); };
  const toText = html => {
    const d = document.createElement('div'); d.style.cssText = 'position:fixed;left:-9999px;top:0;white-space:pre-wrap';
    d.innerHTML = html; $$('input[type=checkbox]', d).forEach(i => i.replaceWith(i.checked ? '[x] ' : '[ ] '));
    document.body.appendChild(d); const t = d.innerText.replace(/\u00a0/g, ' ').trim(); d.remove(); return t;
  };
  const inl = s => esc(s)
    .replace(/!\[([^\]]*)\]\(((?:https?:|data:image\/)[^)\s]+)\)/g, '<img alt="$1" src="$2">')
    .replace(/\[([^\]]+)\]\(((?:https?:|mailto:|#)[^)\s]*)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>').replace(/~~(.+?)~~/g, '<s>$1</s>');
  const LI = /^\s*([-*+]|\d+\.)\s+/;
  const fromMd = src => {
    const L = src.replace(/\r/g, '').split('\n'); let h = '', i = 0, m; const para = [];
    const flush = () => { if (para.length) { h += `<p>${para.map(inl).join('<br>')}</p>`; para.length = 0; } };
    while (i < L.length) {
      const l = L[i];
      if (/^```/.test(l)) { flush(); const c = []; i++; while (i < L.length && !/^```/.test(L[i])) c.push(L[i++]); h += `<pre>${esc(c.join('\n'))}</pre>`; }
      else if ((m = l.match(/^(#{1,6})\s+(.*)/))) { flush(); const n = Math.min(m[1].length, 3); h += `<h${n}>${inl(m[2])}</h${n}>`; }
      else if (/^(-{3,}|\*{3,})\s*$/.test(l)) { flush(); h += '<hr>'; }
      else if (LI.test(l)) {
        flush(); const ord = /^\s*\d+\./.test(l); let todo = false; const items = [];
        while (i < L.length && LI.test(L[i])) {
          let t = L[i].replace(LI, ''); const k = t.match(/^\[( |x|X)\]\s*/);
          if (k) { todo = true; t = `<input type="checkbox"${k[1] !== ' ' ? ' checked' : ''}>&nbsp;` + inl(t.slice(k[0].length)); } else t = inl(t);
          items.push(`<li>${t}</li>`); i++;
        }
        i--; const tag = ord ? 'ol' : 'ul'; h += `<${tag}${todo ? ' class="todo"' : ''}>${items.join('')}</${tag}>`;
      }
      else if ((m = l.match(/^>\s?(.*)/))) { flush(); h += `<blockquote>${inl(m[1])}</blockquote>`; }
      else if (/^\|.*\|\s*$/.test(l)) {
        flush(); const rows = [];
        while (i < L.length && /^\|.*\|\s*$/.test(L[i])) { if (!/^\|[\s:|-]+\|$/.test(L[i])) rows.push(L[i].trim().slice(1, -1).split(/(?<!\\)\|/).map(c => inl(c.trim().replace(/\\\|/g, '|')))); i++; }
        i--; h += '<table><tbody>' + rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table><p><br></p>';
      }
      else if (!l.trim()) flush();
      else para.push(l);
      i++;
    }
    flush(); return h;
  };
  return { toMd, toText, fromMd };
})();

/* ===================== UI helpers (modal, menu, toast, confirm) ===================== */
const UI = (() => {
  const modals = []; let openMenu = null;
  const closeMenu = () => { if (openMenu) { openMenu.remove(); openMenu = null; } };
  const modal = ({ title, body, actions = [], onClose }) => {
    const back = document.createElement('div'); back.className = 'modal-back';
    back.innerHTML = `<div class="modal" role="dialog" aria-modal="true"><header><h2>${esc(title)}</h2><button class="icon-btn" data-x title="关闭">${ic('x')}</button></header><div class="m-body"></div><footer></footer></div>`;
    const mb = $('.m-body', back); typeof body === 'string' ? (mb.innerHTML = body) : mb.appendChild(body);
    const close = () => { const k = modals.indexOf(entry); if (k > -1) modals.splice(k, 1); back.remove(); onClose?.(); };
    const entry = { close };
    actions.forEach(a => {
      const b = document.createElement('button'); b.className = 'btn' + (a.kind ? ' ' + a.kind : ''); b.textContent = a.label;
      b.onclick = () => { if (!a.onClick || a.onClick(close) !== false) close(); }; $('footer', back).appendChild(b);
    });
    if (!actions.length) $('footer', back).remove();
    $('[data-x]', back).onclick = close;
    back.addEventListener('mousedown', e => { if (e.target === back) close(); });
    back.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('input') && actions.length) { e.preventDefault(); $('footer .primary', back)?.click(); } });
    document.body.appendChild(back); modals.push(entry);
    ($('input,button.primary', mb) || $('.btn.primary', back))?.focus();
    return { close, el: back };
  };
  const confirmBox = (title, msg, okLabel = '确定', kind = 'primary') => new Promise(res => {
    let done = false; const fin = v => { if (!done) { done = true; res(v); } };
    modal({ title, body: `<p>${esc(msg)}</p>`, onClose: () => fin(false), actions: [{ label: '取消' }, { label: okLabel, kind, onClick: () => fin(true) }] });
  });
  const menu = (anchor, items) => {
    closeMenu(); const m = document.createElement('div'); m.className = 'menu';
    items.forEach(it => {
      if (it === '-') return m.appendChild(document.createElement('hr'));
      const b = document.createElement('button'); b.className = it.on ? 'on' : ''; b.innerHTML = (it.icon ? ic(it.icon, 16) : '') + `<span>${esc(it.label)}</span>` + (it.on ? `<span style="margin-left:auto">${ic('check', 16)}</span>` : '');
      b.onclick = () => { closeMenu(); it.onClick(); }; m.appendChild(b);
    });
    document.body.appendChild(m); const r = anchor.getBoundingClientRect(), w = m.offsetWidth;
    m.style.top = Math.min(r.bottom + 6, innerHeight - m.offsetHeight - 8) + 'px';
    m.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + 'px'; openMenu = m;
    setTimeout(() => document.addEventListener('mousedown', function h(e) { if (!m.contains(e.target)) { closeMenu(); } document.removeEventListener('mousedown', h); }), 0);
  };
  const toast = msg => { const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 2200); };
  const escape = () => { if (openMenu) { closeMenu(); return true; } if (modals.length) { modals[modals.length - 1].close(); return true; } return false; };
  return { modal, confirmBox, menu, toast, escape };
})();

/* ===================== App ===================== */
const D = Store.data;
const state = { view: 'all', tag: null, q: '', sel: null };
const el = {
  app: $('#app'), main: $('#main'), nav: $('#nav'), tagList: $('#tagList'), storage: $('#storage'), list: $('#noteList'),
  search: $('#search'), listTitle: $('#listTitle'), empty: $('#empty'), editor: $('#editor'), title: $('#title'), content: $('#content'),
  noteTags: $('#noteTags'), wc: $('#wordCount'), saveState: $('#saveState'), fav: $('#favBtn'), del: $('#delBtn'), restore: $('#restoreBtn'),
  heading: $('#headingSel'), fs: $('#fsBtn'), toolbar: $('#toolbar'),
};
const now = () => Date.now();
const noteById = id => D.notes.find(n => n.id === id);
const tagById = id => D.tags.find(t => t.id === id);
const plain = html => (new DOMParser().parseFromString(html || '', 'text/html').body.textContent || '').replace(/\s+/g, ' ').trim();
const countWords = t => (t.match(/[\u4e00-\u9fff]/g) || []).length + (t.match(/[A-Za-z0-9_]+/g) || []).length;
const fmtTime = ts => {
  const d = new Date(ts), n = new Date(), dayOf = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((dayOf(n) - dayOf(d)) / 864e5), hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (diff === 0) return '今天 ' + hm; if (diff === 1) return '昨天 ' + hm;
  return d.getFullYear() === n.getFullYear() ? `${d.getMonth() + 1}月${d.getDate()}日` : `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`;
};
const VIEWS = [['all', 'home', '全部笔记'], ['fav', 'star', '我的收藏'], ['recent', 'clock', '最近编辑'], ['trash', 'trash', '回收站']];
const SORTS = { updated: '最近更新', created: '创建时间', title: '标题' };
const live = n => !n.trashed;
const counts = () => ({
  all: D.notes.filter(live).length, fav: D.notes.filter(n => live(n) && n.fav).length,
  recent: D.notes.filter(n => live(n) && now() - n.updated < 7 * Store.day).length, trash: D.notes.filter(n => n.trashed).length,
});
const visible = () => {
  let r = D.notes.filter(n => state.view === 'trash' ? n.trashed : live(n));
  if (state.view === 'fav') r = r.filter(n => n.fav);
  if (state.view === 'recent') r = r.filter(n => now() - n.updated < 7 * Store.day);
  if (state.tag) r = r.filter(n => n.tags.includes(state.tag));
  const queryTerms = NoteSearch.terms(state.q);
  if (queryTerms.length) r = r.filter(n => NoteSearch.matches(queryTerms, n.title, plain(n.html), n.tags.map(tagById).filter(Boolean).map(t => t.name)));
  const s = D.ui.sort;
  return r.sort((a, b) => s === 'title' ? (a.title || '').localeCompare(b.title || '', 'zh') : b[s] - a[s]);
};

/* ---- persistence ---- */
let saveTimer = null, dirty = false;
const setStatus = t => { el.saveState.textContent = t; };
const commit = () => {
  clearTimeout(saveTimer); saveTimer = null; dirty = false;
  const ok = Store.save();
  if (!ok) { setStatus('保存失败：存储空间不足（请删除大图或笔记）'); UI.toast('保存失败：浏览器存储空间已满'); }
  renderAll(false);
};
const touch = () => { dirty = true; setStatus('保存中…'); clearTimeout(saveTimer); saveTimer = setTimeout(commit, 600); };
const flush = (manual = false) => {
  if (dirty || manual) {
    clearTimeout(saveTimer); saveTimer = null; dirty = false;
    Store.flush();
    if (manual) UI.toast('正在保存到本地数据');
  }
};

/* ---- rendering ---- */
const renderNav = () => {
  const c = counts();
  el.nav.innerHTML = VIEWS.map(([id, i, label]) => `<button class="nav-item${state.view === id && !state.tag ? ' active' : ''}" data-view="${id}">${ic(i, 20)}<span>${label}</span><span class="cnt">${c[id]}</span></button>`).join('');
  el.tagList.innerHTML = D.tags.length ? D.tags.map(t => `<li><button class="tag-item${state.tag === t.id ? ' active' : ''}" data-tag="${t.id}"><span class="dot" style="background:${esc(t.color)}"></span><span>${esc(t.name)}</span><span class="cnt">${D.notes.filter(n => live(n) && n.tags.includes(t.id)).length}</span></button></li>`).join('') : '<li class="list-empty" style="padding:8px 14px;text-align:left">暂无标签</li>';
};
const renderStorage = () => {
  const used = Store.size(), pct = Math.min(100, used / Store.QUOTA * 100), f = b => b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
  el.storage.innerHTML = `<div class="ring" style="--p:${pct.toFixed(1)}"></div><div class="st-text"><b>存储空间</b>${f(used)} / 5 MB<div class="st-bar"><i style="width:${pct.toFixed(1)}%"></i></div><div style="font-size:10px;color:var(--muted);margin-top:3px">${esc(Store.modeLabel)}</div></div>`;
};
const renderList = () => {
  const list = visible(), grid = D.ui.layout === 'grid';
  $('#clearSearch').hidden = !state.q;
  el.list.className = 'note-list' + (grid ? ' grid' : '');
  $$('#layoutSeg button').forEach(b => b.classList.toggle('on', b.dataset.layout === D.ui.layout));
  el.listTitle.textContent = state.tag ? `标签：${tagById(state.tag)?.name || ''}` : VIEWS.find(v => v[0] === state.view)[2];
  if (!list.length) {
    el.list.innerHTML = `<div class="list-empty"><strong>${state.q ? '没有匹配的笔记' : state.view === 'trash' ? '回收站是空的' : '这里还没有笔记'}</strong><span>${state.q ? '试试更短的关键词，或清除搜索。' : state.view === 'trash' ? '删除的笔记会暂时保留在这里。' : '新建一篇笔记，开始记录。'}</span></div>`; return;
  }
  el.list.innerHTML = list.map(n => {
    const dots = n.tags.map(tagById).filter(Boolean).slice(0, 2).map(t => `<span class="card-tag"><i class="dot" style="background:${esc(t.color)}"></i>${highlightSearch(t.name)}</span>`).join('');
    const acts = n.trashed
      ? `<button data-act="restore" title="恢复">${ic('rotate-ccw', 15)}</button><button class="danger" data-act="purge" title="永久删除">${ic('trash', 15)}</button>`
      : `<button class="${n.fav ? 'on' : ''}" data-act="fav" title="${n.fav ? '取消收藏' : '收藏'}">${ic('star', 15)}</button><button class="danger" data-act="del" title="删除">${ic('trash', 15)}</button>`;
    const preview = NoteSearch.excerpt(plain(n.html), NoteSearch.terms(state.q));
    return `<article class="note-card${n.id === state.sel ? ' active' : ''}" data-id="${n.id}" tabindex="0"><span class="note-ico">${ic('file-text', 18)}</span><div class="note-body"><h3>${highlightSearch(n.title || '无标题笔记')}</h3><p>${highlightSearch(preview || '空白笔记')}</p><div class="note-foot"><time>${fmtTime(n.updated)}</time>${dots}</div></div><div class="note-acts">${acts}</div></article>`;
  }).join('');
};
function highlightSearch(value) {
  const text = String(value), terms = NoteSearch.terms(state.q).sort((a, b) => b.length - a.length);
  if (!terms.length) return esc(text);
  const lower = text.toLowerCase(); let result = '', pos = 0;
  while (pos < text.length) {
    let index = -1, match = '';
    for (const term of terms) { const i = lower.indexOf(term, pos); if (i >= 0 && (index < 0 || i < index)) { index = i; match = term; } }
    if (index < 0) return result + esc(text.slice(pos));
    result += esc(text.slice(pos, index)) + `<mark>${esc(text.slice(index, index + match.length))}</mark>`;
    pos = index + match.length;
  }
  return result;
}
const renderAll = (full = true) => { renderNav(); renderList(); renderStorage(); if (full) renderEditor(); else renderNoteMeta(); };

/* ---- editor state ---- */
const renderNoteMeta = () => {
  const n = noteById(state.sel); if (!n) return;
  el.noteTags.innerHTML = n.tags.map(tagById).filter(Boolean).map(t => `<span class="chip"><span class="dot" style="background:${esc(t.color)}"></span>${esc(t.name)}</span>`).join('') +
    (n.trashed ? '' : `<button class="chip add" id="editTagsBtn">${ic('tag', 13)}${n.tags.length ? '编辑标签' : '添加标签'}</button>`);
  el.fav.classList.toggle('on', n.fav); el.fav.innerHTML = ic('star'); el.fav.title = n.fav ? '取消收藏' : '收藏';
  el.del.innerHTML = ic(n.trashed ? 'trash' : 'trash'); el.del.title = n.trashed ? '永久删除' : '移到回收站';
  el.restore.hidden = !n.trashed; el.fav.hidden = n.trashed;
};
const updateCounters = () => {
  const t = el.content.textContent; el.wc.textContent = `${countWords(t)} 字`;
  el.content.classList.toggle('is-empty', !t.trim() && !el.content.querySelector('img,table,li,input,hr'));
};
function renderEditor() {
  const n = noteById(state.sel);
  el.empty.hidden = !!n; el.editor.hidden = !n;
  if (!n) { el.main.classList.remove('editing'); return; }
  el.title.value = n.title; el.content.innerHTML = n.html;
  const ro = n.trashed; el.title.disabled = ro; el.content.contentEditable = String(!ro);
  $$('button,select', el.toolbar).forEach(b => { if (b.id !== 'fsBtn') b.disabled = ro; });
  renderNoteMeta(); updateCounters(); Attachments.render();
  setStatus(ro ? '回收站中的笔记为只读，可恢复后编辑' : Store.label);
}
const select = (id, open = true) => {
  flush(); state.sel = id; renderList(); renderEditor();
  if (open && id) el.main.classList.add('editing');
};

/* ---- note actions ---- */
const createNote = (init = {}) => {
  flush(); if (state.view === 'trash' || state.view === 'recent' || state.view === 'fav') { state.view = 'all'; }
  state.q = ''; el.search.value = '';
  const n = { id: uid(), title: '', html: '', tags: state.tag ? [state.tag] : [], fav: false, trashed: false, created: now(), updated: now(), ...init };
  D.notes.unshift(n); Store.save(); state.sel = n.id; renderAll(); el.main.classList.add('editing');
  if (!init.title && !init.html) el.title.focus(); return n;
};
const setTrash = (n, v) => { n.trashed = v; n.updated = v ? n.updated : now(); if (state.sel === n.id && v) state.sel = null; Store.save(); renderAll(); UI.toast(v ? '已移到回收站' : '已恢复笔记'); };
const purge = async n => {
  if (!(await UI.confirmBox('永久删除', `“${n.title || '无标题笔记'}”将被永久删除，无法恢复。`, '永久删除', 'danger'))) return;
  D.notes.splice(D.notes.indexOf(n), 1); if (state.sel === n.id) state.sel = null; Store.save(); renderAll();
};
const toggleFav = n => { n.fav = !n.fav; Store.save(); renderNav(); renderList(); if (state.sel === n.id) renderNoteMeta(); };
const download = (name, text, mime) => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: mime + ';charset=utf-8' }));
  a.download = name.replace(/[\\/:*?"<>|]/g, '_') + (mime === 'text/markdown' ? '.md' : '.txt'); document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
const exportNote = (n, kind) => {
  flush(); const t = n.title || '无标题笔记';
  kind === 'md' ? download(t, `# ${t}\n\n${Md.toMd(n.html)}\n`, 'text/markdown') : download(t, `${t}\n\n${Md.toText(n.html)}\n`, 'text/plain');
};
const importFiles = async files => {
  let c = 0;
  for (const f of files) {
    const txt = await f.text(), name = f.name.replace(/\.(md|markdown|txt)$/i, ''), m = txt.match(/^\s*#\s+(.+)\n?/);
    const n = { id: uid(), title: m ? m[1].trim() : name, html: Md.fromMd(m ? txt.slice(m[0].length) : txt), tags: [], fav: false, trashed: false, created: now(), updated: now() };
    D.notes.unshift(n); state.sel = n.id; c++;
  }
  if (c) { state.view = 'all'; state.tag = null; if (!Store.save()) UI.toast('导入内容过大，保存失败'); renderAll(); el.main.classList.add('editing'); UI.toast(`已导入 ${c} 篇笔记`); }
};

/* ---- tags ---- */
const PALETTE = ['#f5a524', '#7c83e6', '#f2c230', '#8b8f94', '#3fae71', '#e5677a', '#3b9ede'];
const openTagManager = () => {
  const box = document.createElement('div'); box.style.cssText = 'display:flex;flex-direction:column;gap:10px';
  const draw = () => {
    box.innerHTML = D.tags.map(t => `<div class="tag-row" data-id="${t.id}"><input type="color" value="${esc(t.color)}" aria-label="颜色"><input type="text" value="${esc(t.name)}" maxlength="12" aria-label="标签名称"><span class="cnt">${D.notes.filter(n => n.tags.includes(t.id)).length} 篇</span><button class="icon-btn" data-del title="删除标签">${ic('trash', 16)}</button></div>`).join('') +
      `<div class="tag-row" style="margin-top:6px"><input type="color" id="ntColor" value="${PALETTE[D.tags.length % PALETTE.length]}"><input type="text" id="ntName" placeholder="新标签名称" maxlength="12"><button class="btn primary" id="ntAdd" style="height:34px">添加</button></div>`;
  };
  draw();
  const addTag = () => { const name = $('#ntName', box).value.trim(); if (!name) return $('#ntName', box).focus(); if (D.tags.some(t => t.name === name)) return UI.toast('标签已存在'); D.tags.push({ id: uid(), name, color: $('#ntColor', box).value }); Store.save(); draw(); renderAll(false); };
  box.addEventListener('click', async e => {
    if (e.target.closest('#ntAdd')) return addTag();
    const row = e.target.closest('[data-id]'); if (!row || !e.target.closest('[data-del]')) return;
    const t = tagById(row.dataset.id); if (!(await UI.confirmBox('删除标签', `删除标签“${t.name}”？笔记不会被删除。`, '删除', 'danger'))) return;
    D.tags.splice(D.tags.indexOf(t), 1); D.notes.forEach(n => { n.tags = n.tags.filter(x => x !== t.id); }); if (state.tag === t.id) state.tag = null;
    Store.save(); draw(); renderAll(false);
  });
  box.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'ntName') { e.preventDefault(); e.stopPropagation(); addTag(); } });
  box.addEventListener('change', e => {
    const row = e.target.closest('[data-id]'); if (!row) return; const t = tagById(row.dataset.id);
    if (e.target.type === 'color') t.color = e.target.value;
    else { const v = e.target.value.trim(); if (!v || D.tags.some(x => x !== t && x.name === v)) { e.target.value = t.name; return; } t.name = v; }
    Store.save(); renderAll(false);
  });
  UI.modal({ title: '标签管理', body: box, actions: [{ label: '完成', kind: 'primary' }] });
};
const openNoteTags = n => {
  const box = document.createElement('div'); box.style.cssText = 'display:flex;flex-direction:column;gap:12px';
  const draw = () => {
    box.innerHTML = `<div class="chip-pick">${D.tags.map(t => `<button class="chip${n.tags.includes(t.id) ? ' on' : ''}" data-t="${t.id}"><span class="dot" style="background:${esc(t.color)}"></span>${esc(t.name)}</button>`).join('') || '<span style="color:var(--muted)">还没有标签，先创建一个</span>'}</div>
      <div class="tag-row"><input type="text" id="nn" placeholder="创建并添加新标签" maxlength="12"><button class="btn" id="nnAdd" style="height:34px">创建</button></div>`;
  };
  const touchNote = () => { n.updated = now(); Store.save(); draw(); renderAll(false); };
  draw();
  const add = () => { const name = $('#nn', box).value.trim(); if (!name) return; let t = D.tags.find(x => x.name === name); if (!t) { t = { id: uid(), name, color: PALETTE[D.tags.length % PALETTE.length] }; D.tags.push(t); } if (!n.tags.includes(t.id)) n.tags.push(t.id); touchNote(); };
  box.addEventListener('click', e => {
    const c = e.target.closest('[data-t]'); if (c) { const id = c.dataset.t; n.tags = n.tags.includes(id) ? n.tags.filter(x => x !== id) : [...n.tags, id]; return touchNote(); }
    if (e.target.closest('#nnAdd')) add();
  });
  box.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'nn') { e.preventDefault(); e.stopPropagation(); add(); } });
  UI.modal({ title: '编辑标签', body: box, actions: [{ label: '完成', kind: 'primary' }] });
};

/* ===================== Editor module ===================== */
const Editor = (() => {
  let range = null; const ed = el.content;
  document.execCommand('defaultParagraphSeparator', false, 'p');
  const inEditor = n => n && ed.contains(n.nodeType === 3 ? n.parentNode : n);
  const restore = () => { ed.focus(); if (range) { const s = getSelection(); s.removeAllRanges(); s.addRange(range); } };
  const edited = () => { const n = noteById(state.sel); if (!n || n.trashed) return; n.title = el.title.value; n.html = ed.innerHTML; n.updated = now(); updateCounters(); touch(); };
  const exec = (cmd, val) => { restore(); document.execCommand(cmd, false, val); edited(); };
  const insertHTML = html => exec('insertHTML', html);
  const syncToolbar = () => {
    const s = getSelection(); if (!s.rangeCount || !inEditor(s.anchorNode)) return;
    range = s.getRangeAt(0).cloneRange(); const e = s.anchorNode.nodeType === 3 ? s.anchorNode.parentElement : s.anchorNode;
    const h = e.closest('h1,h2,h3'); el.heading.value = h ? h.tagName.toLowerCase() : '';
    ['bold', 'italic', 'underline', 'strikeThrough'].forEach(c => $(`[data-cmd=${c}]`)?.classList.toggle('on', document.queryCommandState(c)));
  };
  const compress = file => new Promise((res, rej) => {
    const r = new FileReader(); r.onerror = rej;
    r.onload = () => { const img = new Image(); img.onerror = rej; img.onload = () => {
      const k = Math.min(1, 1200 / img.width), c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height); res(c.toDataURL('image/jpeg', .82));
    }; img.src = r.result; }; r.readAsDataURL(file);
  });
  const insertImage = async f => { try { insertHTML(`<img src="${await compress(f)}" alt="">`); } catch { UI.toast('图片读取失败'); } };
  const linkDialog = () => {
    restore(); const saved = range, sel = String(getSelection());
    const body = document.createElement('div'); body.innerHTML = `<label class="field">链接地址<input type="url" id="lu" placeholder="https://" value="https://"></label><label class="field">显示文字（可选）<input type="text" id="lt" value="${esc(sel)}"></label>`;
    UI.modal({ title: '插入超链接', body, actions: [{ label: '取消' }, { label: '插入', kind: 'primary', onClick: () => {
      let u = $('#lu', body).value.trim(); if (!u) return false; if (!/^(https?:|mailto:|#)/i.test(u)) u = 'https://' + u;
      const t = $('#lt', body).value.trim() || u; range = saved; insertHTML(`<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>&nbsp;`);
    } }] });
  };
  const tableDialog = () => {
    restore(); const saved = range, body = document.createElement('div');
    body.innerHTML = '<div class="row"><label class="field">行数<input type="number" id="tr" min="1" max="20" value="3"></label><label class="field">列数<input type="number" id="tc" min="1" max="8" value="3"></label></div><p style="color:var(--muted);font-size:12.5px">第一行将作为表头样式显示。</p>';
    UI.modal({ title: '插入表格', body, actions: [{ label: '取消' }, { label: '插入', kind: 'primary', onClick: () => {
      const r = Math.min(20, Math.max(1, +$('#tr', body).value || 3)), c = Math.min(8, Math.max(1, +$('#tc', body).value || 3));
      range = saved; insertHTML('<table><tbody>' + `<tr>${'<td><br></td>'.repeat(c)}</tr>`.repeat(r) + '</tbody></table><p><br></p>');
    } }] });
  };
  const toggleFs = () => { const on = el.app.classList.toggle('fs'); el.fs.innerHTML = ic(on ? 'minimize' : 'maximize'); el.fs.title = on ? '退出全屏' : '全屏编辑'; };
  const run = c => ({
    bold: () => exec('bold'), italic: () => exec('italic'), underline: () => exec('underline'), strikeThrough: () => exec('strikeThrough'),
    ol: () => exec('insertOrderedList'), ul: () => exec('insertUnorderedList'), undo: () => exec('undo'), redo: () => exec('redo'),
    task: () => insertHTML('<ul class="todo"><li><input type="checkbox">&nbsp;</li></ul>'),
    link: linkDialog, table: tableDialog, image: () => { restore(); $('#imgInput').click(); }, fullscreen: toggleFs,
  }[c]?.());

  el.toolbar.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
  el.toolbar.addEventListener('click', e => { const b = e.target.closest('[data-cmd]'); if (b) run(b.dataset.cmd); });
  el.heading.addEventListener('change', () => exec('formatBlock', el.heading.value ? `<${el.heading.value}>` : '<p>'));
  $('#imgInput').addEventListener('change', e => { const f = e.target.files[0]; e.target.value = ''; if (f) insertImage(f); });
  document.addEventListener('selectionchange', syncToolbar);
  el.title.addEventListener('input', edited);
  el.title.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); ed.focus(); } });

  /* Markdown shortcuts: type marker + space at line start */
  const MD = [[/^(#{1,3})[ \u00a0]$/, m => ['formatBlock', `<h${m[1].length}>`]], [/^[-*+][ \u00a0]$/, () => ['insertUnorderedList']], [/^1\.[ \u00a0]$/, () => ['insertOrderedList']],
    [/^>[ \u00a0]$/, () => ['formatBlock', '<blockquote>']], [/^\[\][ \u00a0]$/, () => ['task']]];
  const mdShortcut = () => {
    const s = getSelection(); if (!s.rangeCount || s.anchorNode.nodeType !== 3 || !inEditor(s.anchorNode)) return;
    const node = s.anchorNode, text = node.textContent;
    for (const [re, f] of MD) { const m = text.match(re); if (m && s.anchorOffset === text.length) {
      const r = document.createRange(); r.selectNodeContents(node); s.removeAllRanges(); s.addRange(r); document.execCommand('delete');
      const [cmd, val] = f(m); cmd === 'task' ? document.execCommand('insertHTML', false, '<ul class="todo"><li><input type="checkbox">&nbsp;</li></ul>') : document.execCommand(cmd, false, val); return;
    } }
  };
  ed.addEventListener('input', e => { if (e.inputType === 'insertText' && e.data === ' ') mdShortcut(); edited(); });
  ed.addEventListener('change', e => { if (e.target.matches('input[type=checkbox]')) { e.target.toggleAttribute('checked', e.target.checked); edited(); } });
  ed.addEventListener('click', e => { const a = e.target.closest('a'); if (a && (e.ctrlKey || e.metaKey)) window.open(a.href, '_blank', 'noopener'); });
  ed.addEventListener('paste', e => {
    e.preventDefault(); const cd = e.clipboardData, f = [...cd.files].find(x => x.type.startsWith('image/'));
    if (f) insertImage(f); else document.execCommand('insertText', false, cd.getData('text/plain')); edited();
  });
  ed.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey) return; const s = getSelection(); if (!s.rangeCount) return;
    const x = s.anchorNode.nodeType === 3 ? s.anchorNode.parentElement : s.anchorNode, li = x.closest?.('ul.todo > li'); if (!li) return;
    e.preventDefault(); const caret = node => { const r = document.createRange(); r.selectNodeContents(node); r.collapse(false); s.removeAllRanges(); s.addRange(r); };
    if (!li.textContent.replace(/[\u00a0\s]/g, '')) {
      const ul = li.parentElement, p = document.createElement('p'); p.innerHTML = '<br>'; ul.after(p); li.remove(); if (!ul.children.length) ul.remove(); caret(p);
    } else { const nl = document.createElement('li'); nl.innerHTML = '<input type="checkbox">&nbsp;'; li.after(nl); caret(nl); }
    edited();
  });
  return { exec, toggleFs, edited };
})();

/* ===================== Note attachments ===================== */
const Attachments = (() => {
  const SAFE_IMAGE_MIMES = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp']);
  const KIND_LABELS = { image: '图片', audio: '音频', document: '文档', other: '其他' };
  const busy = new WeakMap();
  const messages = new WeakMap();
  const list = $('#attachmentList'), status = $('#attachmentStatus'), count = $('#attachmentCount');
  const addBtn = $('#attachmentAddBtn'), input = $('#attachmentInput');

  const isV2 = () => Store.adapter === 'v2' && Boolean(Store.port);
  const safeImage = a => Boolean(a && a.kind === 'image' && SAFE_IMAGE_MIMES.has(String(a.mime || '').toLowerCase()));
  const fmtSize = n => {
    const b = Number(n) || 0;
    if (b >= 1048576) return (b / 1048576).toFixed(b % 1048576 ? 1 : 0) + ' MB';
    if (b >= 1024) return (b / 1024).toFixed(b % 1024 ? 1 : 0) + ' KB';
    return b + ' B';
  };
  const typeLabel = a => {
    const kind = KIND_LABELS[a.kind] || '文件';
    const mime = String(a.mime || '').split(';')[0].trim();
    return mime && mime !== 'application/octet-stream' ? kind + ' · ' + mime : kind;
  };
  const iconName = a => a.kind === 'image' ? 'image' : a.kind === 'audio' ? 'music' : a.kind === 'document' ? 'file-text' : 'file';
  const errText = e => (e && e.message) ? e.message : '未知错误';
  const setMessage = (n, text, kind) => { if (text) messages.set(n, { text, kind: kind || 'info' }); else messages.delete(n); };
  const contentUrl = (n, a) => { try { return Store.port.attachmentContentUrl(n.id, a.id); } catch { return ''; } };

  const renderStatus = n => {
    const cur = busy.get(n);
    const msg = cur ? { text: cur.text, kind: 'info' } : (n.trashed ? { text: '回收站中的笔记附件为只读，恢复后可管理。', kind: 'info' } : messages.get(n));
    if (!msg) { status.hidden = true; status.textContent = ''; status.className = 'attachments-status'; return; }
    status.hidden = false; status.textContent = msg.text;
    status.className = 'attachments-status' + (msg.kind ? ' ' + msg.kind : '');
  };

  const render = () => {
    const n = noteById(state.sel);
    if (!n) return;
    const v2 = isV2();
    const items = Array.isArray(n.attachments) ? n.attachments : [];
    const locked = Boolean(busy.get(n));
    addBtn.disabled = !v2 || n.trashed || locked;
    addBtn.title = !v2 ? '附件管理需要 V2 数据模式' : n.trashed ? '回收站中的笔记不能添加附件' : locked ? '正在处理附件，请稍候' : '上传附件到当前笔记';
    count.textContent = items.length ? String(items.length) : '';
    renderStatus(n);
    if (!v2) {
      list.innerHTML = '<div class="attachments-empty">附件管理需要 V2 数据模式，当前为兼容模式。</div>';
      return;
    }
    if (!items.length) {
      list.innerHTML = `<div class="attachments-empty">${n.trashed ? '没有附件。' : '还没有附件，点击“添加附件”上传文件。'}</div>`;
      return;
    }
    list.innerHTML = items.map(a => {
      const id = esc(String(a.id || ''));
      const name = esc(a.original_name || '未命名附件');
      const size = fmtSize(a.size);
      const meta = esc(typeLabel(a) + ' · ' + size);
      const uploadedAt = Date.parse(a.created_at || '');
      const detail = esc('SHA256: ' + (a.sha256 || '未知') + (Number.isFinite(uploadedAt) ? ' · 上传于 ' + fmtTime(uploadedAt) : ''));
      const safe = safeImage(a);
      const thumb = safe
        ? `<button type="button" class="att-thumb" data-att-action="preview" data-att-id="${id}" title="${n.trashed ? '只读' : '预览图片'}"${n.trashed ? ' disabled' : ''}><img src="${esc(contentUrl(n, a))}" alt="" loading="lazy"></button>`
        : `<span class="att-ico">${ic(iconName(a), 20)}</span>`;
      const actions = n.trashed ? '' : `<div class="att-actions">
        ${safe ? `<button type="button" class="icon-btn" data-att-action="preview" data-att-id="${id}" title="预览图片">${ic('image', 16)}</button>` : ''}
        <button type="button" class="icon-btn" data-att-action="download" data-att-id="${id}" title="下载">${ic('download', 16)}</button>
        <button type="button" class="icon-btn danger" data-att-action="delete" data-att-id="${id}" title="移除附件">${ic('trash', 16)}</button>
      </div>`;
      return `<article class="att-item" data-att-id="${id}">${thumb}<div class="att-main"><b class="att-name" title="${name}">${name}</b><span class="att-meta" title="${detail}">${meta}${Number.isFinite(uploadedAt) ? ' · ' + fmtTime(uploadedAt) : ''}</span></div>${actions}</article>`;
    }).join('');
  };

  const uploadFiles = async files => {
    const n = noteById(state.sel);
    if (!n || n.trashed || !isV2() || busy.get(n) || !files.length) return;
    busy.set(n, { text: '正在准备上传…' });
    messages.delete(n);
    render();
    let ok = 0, failed = 0, lastError = '';
    try {
      flush();
      await Store.waitForIdle();
      if (!D.notes.includes(n)) throw new Error('笔记已被删除');
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        if (Store.adapter !== 'v2') throw new Error('当前不是 V2 数据模式');
        if (n.trashed) throw new Error('回收站中的笔记不能添加附件');
        busy.set(n, { text: `正在上传 ${i + 1}/${files.length}：${file.name}` });
        render();
        try {
          const created = await Store.port.uploadAttachment(n.id, file);
          const rest = Array.isArray(n.attachments) ? n.attachments.filter(x => x && x.id !== created.id) : [];
          n.attachments = [...rest, created];
          ok++;
          render();
        } catch (error) {
          failed++;
          lastError = errText(error);
          UI.toast(`上传失败：${file.name}：${lastError}`);
        }
      }
    } catch (error) {
      failed = files.length - ok;
      lastError = errText(error);
      UI.toast('上传失败：' + lastError);
    } finally {
      busy.delete(n);
      if (ok || failed) {
        const text = failed ? `${ok} 个上传成功，${failed} 个失败${lastError ? '：' + lastError : ''}` : `已上传 ${ok} 个附件`;
        setMessage(n, text, failed ? 'error' : 'ok');
        if (!failed) UI.toast(`已上传 ${ok} 个附件`);
      }
      render();
    }
  };

  const removeFile = async (n, a) => {
    if (busy.get(n) || n.trashed) return;
    const name = a.original_name || '附件';
    if (!(await UI.confirmBox('移除附件', `确定移除“${name}”吗？如果该附件没有被其他笔记引用，对应文件也会被删除。`, '移除', 'danger'))) return;
    busy.set(n, { text: `正在移除：${name}` });
    messages.delete(n);
    render();
    try {
      const result = await Store.port.deleteAttachment(n.id, a.id);
      n.attachments = (Array.isArray(n.attachments) ? n.attachments : []).filter(x => x && x.id !== a.id);
      const text = result && result.deleted ? `附件已删除：${name}` : '已从当前笔记移除，附件仍被其他笔记引用。';
      setMessage(n, text, 'ok');
      UI.toast(text);
    } catch (error) {
      const text = '删除失败：' + errText(error);
      setMessage(n, text, 'error');
      UI.toast(text);
    } finally {
      busy.delete(n);
      render();
    }
  };

  const downloadFile = async (n, a) => {
    const name = String(a.original_name || 'attachment');
    try {
      const blob = await Store.port.downloadAttachment(n.id, a.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = name.replace(/[\\/:*?"<>|]/g, '_');
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage(n, `已下载：${name}`, 'ok');
      render();
    } catch (error) {
      const text = '下载失败：' + errText(error);
      setMessage(n, text, 'error');
      render();
      UI.toast(text);
    }
  };

  const preview = (n, a) => {
    if (!safeImage(a) || !isV2()) return;
    const box = document.createElement('div');
    box.className = 'att-preview';
    const img = document.createElement('img');
    img.className = 'att-preview-img';
    img.alt = a.original_name || '图片预览';
    img.src = contentUrl(n, a);
    img.addEventListener('error', () => {
      const p = document.createElement('p');
      p.className = 'att-preview-error';
      p.textContent = '图片预览加载失败，请尝试下载附件。';
      box.replaceChildren(p);
    });
    const meta = document.createElement('p');
    meta.className = 'att-preview-meta';
    meta.textContent = `${a.original_name || '未命名附件'} · ${typeLabel(a)} · ${fmtSize(a.size)}`;
    box.append(img, meta);
    UI.modal({
      title: '图片预览', body: box,
      actions: [
        { label: '关闭' },
        { label: '下载', kind: 'primary', onClick: () => { downloadFile(n, a); } },
      ],
    });
  };

  addBtn.addEventListener('click', () => {
    const n = noteById(state.sel);
    if (!n || !isV2() || n.trashed || busy.get(n)) return;
    input.click();
  });
  input.addEventListener('change', e => {
    const files = [...e.target.files];
    e.target.value = '';
    uploadFiles(files);
  });
  list.addEventListener('click', e => {
    const button = e.target.closest('[data-att-action]');
    if (!button) return;
    const n = noteById(state.sel);
    if (!n || n.trashed) return;
    const a = (Array.isArray(n.attachments) ? n.attachments : []).find(x => x && String(x.id) === button.dataset.attId);
    if (!a) return;
    if (button.dataset.attAction === 'download') downloadFile(n, a);
    else if (button.dataset.attAction === 'preview') preview(n, a);
    else if (button.dataset.attAction === 'delete') removeFile(n, a);
  });
  list.addEventListener('error', e => {
    const img = e.target;
    if (img && img.matches && img.matches('.att-thumb img')) img.closest('.att-thumb')?.classList.add('is-broken');
  }, true);

  return { render };
})();

/* ===================== Wiring ===================== */
const closeDrawer = () => el.app.classList.remove('nav-open');
const go = (view, tag = null) => { flush(); state.view = view; state.tag = tag; closeDrawer(); const vis = visible(); if (!vis.some(n => n.id === state.sel)) { state.sel = null; el.main.classList.remove('editing'); } renderAll(); };

el.nav.addEventListener('click', e => { const b = e.target.closest('[data-view]'); if (b) go(b.dataset.view); });
el.tagList.addEventListener('click', e => { const b = e.target.closest('[data-tag]'); if (b) go('all', state.tag === b.dataset.tag ? null : b.dataset.tag); });
$('#tagManageBtn').onclick = openTagManager;
$('#menuBtn').onclick = () => el.app.classList.add('nav-open');
$('#scrim').onclick = closeDrawer;
$('#backBtn').onclick = () => { flush(); el.main.classList.remove('editing'); };
$('#newBar').onclick = () => createNote();
$('#quickNew').onclick = () => { closeDrawer(); createNote(); };
$('#emptyNew').onclick = () => createNote();
$$('#layoutSeg button').forEach(b => b.onclick = () => { D.ui.layout = b.dataset.layout; Store.save(); renderList(); });
$('#sortBtn').onclick = e => UI.menu(e.currentTarget, Object.entries(SORTS).map(([k, v]) => ({ label: '按' + v + '排序', on: D.ui.sort === k, onClick: () => { D.ui.sort = k; Store.save(); renderList(); } })));
el.search.addEventListener('input', () => { state.q = el.search.value; renderList(); });
$('#clearSearch').onclick = () => { el.search.value = ''; state.q = ''; renderList(); el.search.focus(); };
el.search.addEventListener('keydown', e => {
  if (e.key === 'Enter' && state.q.trim()) {
    const first = $('.note-card', el.list);
    if (first) { e.preventDefault(); select(first.dataset.id); el.search.blur(); }
  }
});

el.list.addEventListener('click', e => {
  const card = e.target.closest('.note-card'); if (!card) return; const n = noteById(card.dataset.id), a = e.target.closest('[data-act]');
  if (!a) return select(n.id);
  e.stopPropagation(); ({ fav: () => toggleFav(n), del: () => setTrash(n, true), restore: () => setTrash(n, false), purge: () => purge(n) })[a.dataset.act]();
});
el.list.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('.note-card')) select(e.target.dataset.id); });

el.fav.onclick = () => { const n = noteById(state.sel); if (n) toggleFav(n); };
el.del.onclick = () => { const n = noteById(state.sel); if (n) n.trashed ? purge(n) : setTrash(n, true); };
el.restore.onclick = () => { const n = noteById(state.sel); if (n) setTrash(n, false); };
$('#exportBtn').onclick = e => { const n = noteById(state.sel); if (n) UI.menu(e.currentTarget, [{ label: '导出为 Markdown', icon: 'file-text', onClick: () => exportNote(n, 'md') }, { label: '导出为 TXT', icon: 'file-text', onClick: () => exportNote(n, 'txt') }]); };
el.noteTags.addEventListener('click', e => { if (e.target.closest('#editTagsBtn')) { const n = noteById(state.sel); if (n) openNoteTags(n); } });

const themePrefersDark = () => matchMedia('(prefers-color-scheme: dark)').matches;
const applyTheme = () => {
  const theme = HephaestusTheme.resolveTheme(D.ui.theme, themePrefersDark());
  document.documentElement.dataset.theme = theme;
  $('#themeBtn').innerHTML = ic(theme === 'dark' ? 'sun' : 'moon', 20);
};
$('#themeBtn').onclick = () => { D.ui.theme = HephaestusTheme.nextTheme(D.ui.theme, themePrefersDark()); Store.save(); applyTheme(); };
$('#moreBtn').onclick = e => UI.menu(e.currentTarget, [
  { label: '新建笔记', icon: 'plus', onClick: () => createNote() },
  { label: '导入 Markdown 文件', icon: 'upload', onClick: () => $('#mdInput').click() },
  { label: '批量导出笔记', icon: 'download', onClick: openBatchExport },
  { label: '标签管理', icon: 'tag', onClick: openTagManager },
  { label: '备份与恢复', icon: 'download', onClick: openBackupManager },
  { label: '附件维护', icon: 'paperclip', onClick: openAttachmentMaintenance },
  '-',
  { label: '清空回收站', icon: 'trash', onClick: async () => {
    const c = D.notes.filter(n => n.trashed).length; if (!c) return UI.toast('回收站是空的');
    if (await UI.confirmBox('清空回收站', `将永久删除 ${c} 篇笔记，无法恢复。`, '清空', 'danger')) { D.notes = D.notes.filter(n => !n.trashed); if (!noteById(state.sel)) state.sel = null; Store.save(); renderAll(); }
  } },
]);

function openBatchExport() {
  if (Store.adapter !== 'v2') return UI.toast('批量附件导出需要 V2 数据模式');
  const candidates = visible();
  const trashed = state.view === 'trash';
  const body = document.createElement('div');
  body.innerHTML = `<p>导出为 Markdown、附件和 JSON 元数据组成的 ZIP。</p>
    <p><label><input type="radio" name="exportScope" value="all" checked> 全部正常笔记</label></p>
    <p><label><input type="radio" name="exportScope" value="selected"> 选择当前列表中的笔记${trashed ? '（回收站）' : ''}</label></p>
    <div class="export-choices" hidden></div><p class="export-status" role="status" aria-live="polite"></p>`;
  const choices = $('.export-choices', body), status = $('.export-status', body);
  choices.style.cssText = 'max-height:220px;overflow:auto';
  candidates.forEach(n => {
    const label = document.createElement('label'), check = document.createElement('input');
    check.type = 'checkbox'; check.value = n.id;
    label.style.display = 'block'; label.append(check, document.createTextNode(' ' + (n.title || '无标题笔记')));
    choices.appendChild(label);
  });
  $$('input[name="exportScope"]', body).forEach(r => r.onchange = () => { choices.hidden = r.value !== 'selected'; });
  const dialog = UI.modal({ title: '批量导出笔记', body, actions: [
    { label: '取消' },
    { label: '导出 ZIP', kind: 'primary', onClick: () => { run(); return false; } },
  ] });
  const button = $('footer .primary', dialog.el);
  let running = false;
  async function run() {
    if (running) return;
    const selected = $('input[name="exportScope"]:checked', body).value === 'selected';
    const ids = selected ? $$('input[type="checkbox"]:checked', choices).map(c => c.value) : null;
    if (selected && !ids.length) { status.textContent = '请至少选择一篇笔记。'; return; }
    running = true; button.disabled = true; status.textContent = '正在准备导出…';
    try {
      const desktop = document.documentElement.dataset.desktop === '1';
      const handle = !desktop && window.showSaveFilePicker
        ? await window.showSaveFilePicker({ suggestedName: 'Hephaestus-Export.zip' }) : null;
      if (dirty) throw new Error('请先保存当前笔记，再导出。');
      await Store.waitForIdle();
      if (Store.lastError || Store.conflict) throw new Error('请先解决笔记保存问题后再导出。');
      let summary;
      if (desktop) {
        const api = await waitForDesktopBridge();
        if (!api?.export_notes) throw new Error('桌面保存接口不可用。');
        const result = await api.export_notes(ids, selected && trashed);
        if (result.status === 'cancelled') { status.textContent = '已取消。'; return; }
        if (result.status !== 'complete') throw new Error(result.message || '导出失败。');
        summary = { notes: result.summary.note_count, attachments: result.summary.attachment_count, warnings: result.summary.warnings.length };
        status.textContent = `已保存到 ${result.location}。`;
      } else {
        const params = new URLSearchParams();
        if (selected) { ids.forEach(id => params.append('ids', id)); if (trashed) params.set('trashed', 'true'); }
        const url = '/api/v2/exports/notes?' + params;
        const response = await fetch(url, handle ? {} : { method: 'HEAD' });
        if (!response.ok) throw new Error('导出请求失败，请检查数据状态。');
        summary = { notes: response.headers.get('X-Export-Notes'), attachments: response.headers.get('X-Export-Attachments'), warnings: Number(response.headers.get('X-Export-Warnings')) };
        // Stream to the browser's save picker when available.
        if (handle) {
          const output = await handle.createWritable();
          await response.body.pipeTo(output);
        } else {
          const a = document.createElement('a');
          a.href = url; a.download = 'Hephaestus-Export.zip'; a.click();
        }
        status.textContent = handle ? '已保存。' : '已提交浏览器下载，以下为预检结果。';
      }
      status.textContent += ` ${summary.notes} 篇笔记，${summary.attachments} 个附件。` + (summary.warnings ? ` ${summary.warnings} 个附件失败，请查看 manifest.json。` : ' 无附件警告。');
    } catch (error) {
      status.textContent = error.name === 'AbortError' ? '已取消。' : (error.message || '导出失败。');
    } finally { running = false; button.disabled = false; }
  }
}
$('#mdInput').addEventListener('change', e => { importFiles([...e.target.files]); e.target.value = ''; });

/* ===================== Backup & restore ===================== */
const BACKUP_ERROR_LABELS = {
  manifest_missing: '缺少 manifest',
  manifest_invalid: 'manifest 损坏',
  backup_size_mismatch: '文件大小不符',
  backup_checksum_mismatch: 'SHA256 不符',
  backup_schema_mismatch: '数据结构不符',
  unsupported_backup: '备份版本过新',
  unsupported_schema: '数据结构不兼容',
  corrupt_database: '数据库损坏',
  database_locked: '数据库正被占用',
  restore_requires_offline: '需要离线恢复',
  attachment_missing: '附件缺失',
  attachment_unreadable: '附件无法读取',
  attachment_path_invalid: '附件路径不安全',
  attachment_metadata_invalid: '附件记录无效',
  attachment_size_mismatch: '附件大小不符',
  attachment_checksum_mismatch: '附件 SHA256 不符',
  attachment_manifest_mismatch: '附件清单与数据库不一致',
  attachment_safety_required: '需要安全副本',
  attachment_restore_failed: '附件恢复失败',
  restore_verification_failed: '恢复后校验失败',
  restore_rollback_failed: '自动回滚失败',
};
const backupErrorText = err => {
  const detail = err && err.data && err.data.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object' && detail.message) return detail.message;
  return (err && err.message) || '操作失败';
};
const backupRequest = async (method, path, body) => {
  const response = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
    cache: 'no-store',
  });
  let data = null;
  try { data = await response.json(); } catch { /* non-JSON error body */ }
  if (!response.ok) {
    const error = new Error('backup request failed');
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
};
const backupSize = bytes => {
  const n = Number(bytes) || 0;
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
  if (n >= 1024) return Math.max(1, Math.round(n / 1024)) + ' KB';
  return n + ' B';
};
const backupTime = value => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '未知时间' : date.toLocaleString('zh-CN', { hour12: false });
};
const backupName = item => String(item && item.name || '').split(/[\\/]/).pop();

const askRestoreWord = name => new Promise(resolve => {
  let done = false;
  const finish = value => { if (!done) { done = true; resolve(value); } };
  const modal = UI.modal({
    title: '再次确认恢复',
    body: '<p>即将用备份 <b>' + esc(name) + '</b> 覆盖当前数据库和附件目录。此操作不可撤销，恢复前会自动为数据库和附件创建安全副本。</p>' +
      '<label class="field">请输入 <b>RESTORE</b> 确认<input id="backupConfirmInput" type="text" autocomplete="off" spellcheck="false"></label>',
    onClose: () => finish(false),
    actions: [
      { label: '取消' },
      { label: '确认恢复', kind: 'danger', onClick: () => {
        const input = $('#backupConfirmInput', modal.el);
        if (!input || input.value.trim() !== 'RESTORE') {
          if (input) { input.setAttribute('aria-invalid', 'true'); input.focus(); }
          return false;
        }
        finish(true);
      } },
    ],
  });
});

const openBackupManager = async () => {
  flush(true);
  try { await Store.waitForIdle(); } catch { /* continue with cached data */ }
  const desktop = document.documentElement.dataset.desktop === '1';
  const modal = UI.modal({
    title: '备份与恢复',
    body: '<p class="backup-hint">正在读取备份列表…</p>',
    actions: [{ label: '关闭' }],
  });
  const body = $('.m-body', modal.el);
  let list = null;
  const setStatus = (text, kind) => {
    const node = $('#backupStatus', body);
    if (node) { node.textContent = text; node.className = 'backup-status' + (kind ? ' ' + kind : ''); }
  };
  const render = () => {
    if (!list) return;
    const items = Array.isArray(list.items) ? list.items : [];
    const rows = items.length ? items.map(item => {
      const valid = Boolean(item.valid);
      const error = item.error ? (BACKUP_ERROR_LABELS[item.error] || item.error) : '';
      const attachments = item.attachments_included
        ? ' · 含 ' + Number(item.attachment_count || 0) + ' 个附件 · ' + backupSize(item.attachment_size)
        : ' · 仅数据库（旧备份）';
      const completeness = item.attachments_included
        ? (item.attachments_complete ? ' · 附件完整' : ' · 附件不完整')
        : '';
      const badge = valid ? '<span class="backup-badge ok">完整性已校验' + esc(completeness) + '</span>'
        : '<span class="backup-badge bad">不可用' + (error ? ' · ' + esc(error) : '') + '</span>';
      const digest = item.sha256 ? '<span class="backup-sha">SHA256 ' + esc(String(item.sha256).slice(0, 12)) + '…</span>' : '';
      const restore = desktop
        ? '<button class="btn" data-bk="restore" data-name="' + esc(item.name) + '"' + (valid ? '' : ' disabled') + '>恢复</button>'
        : '<button class="btn" disabled title="恢复仅在 Windows 桌面版可用">恢复</button>';
      return '<div class="backup-item"><div class="backup-main"><b>' + esc(item.name) + '</b>' +
        '<span>' + backupTime(item.created_at || item.modified_at) + ' · ' + backupSize(item.size) + esc(attachments) + '</span>' +
        '<span class="backup-meta">' + badge + digest + '</span></div>' +
        '<div class="backup-actions"><button class="btn" data-bk="verify" data-name="' + esc(item.name) + '">校验</button>' + restore + '</div></div>';
    }).join('') : '<div class="backup-empty">还没有备份。点击“创建备份”生成第一份。</div>';
    body.innerHTML = '<div class="backup-toolbar"><div><b>本地数据备份（数据库 + 附件）</b>' +
      '<p class="backup-hint">备份包含当前数据库和被笔记引用的附件，保存在应用数据目录的 backups 文件夹；附件目录中没有数据库记录的文件不会进入备份。旧备份可能只含数据库。</p>' +
      '<p class="backup-hint">恢复会整体替换当前数据库和 attachments 目录，备份未包含的附件文件不会保留；替换前会为数据库和旧附件目录分别创建安全副本，失败时自动回滚。</p>' +
      '<p class="backup-hint">SHA256 只用于检查文件与 manifest 是否一致，不能证明备份来源可信；请只恢复自己创建的备份。</p>' +
      (desktop ? '' : '<p class="backup-hint">Web 模式可创建和校验备份；恢复仅在 Windows 桌面版可用。</p>') +
      '</div><button class="btn primary" data-bk="create">创建备份</button></div>' +
      '<div id="backupStatus" class="backup-status" role="status"></div>' +
      '<div class="backup-list">' + rows + '</div>';
  };
  const refresh = async () => {
    try {
      list = await backupRequest('GET', '/api/v2/backup/list');
      render();
    } catch (error) {
      list = null;
      body.innerHTML = '<p class="backup-hint">无法读取备份列表：' + esc(backupErrorText(error)) + '</p>' +
        '<p class="backup-hint">请确认桌面版后端已启动，或稍后重试。</p>';
    }
  };
  body.addEventListener('click', async event => {
    const button = event.target.closest('[data-bk]');
    if (!button || button.disabled) return;
    const action = button.dataset.bk;
    if (action === 'create') {
      setStatus('正在创建备份…');
      try {
        flush(true);
        await Store.waitForIdle();
        const data = await backupRequest('POST', '/api/v2/backup/create');
        const created = data.backup || {};
        const contents = created.attachments_included
          ? '（含 ' + Number(created.attachment_count || 0) + ' 个附件）'
          : '（仅数据库）';
        UI.toast('备份已创建');
        await refresh();
        setStatus('已创建备份：' + backupName({ name: created.destination }) + contents);
      } catch (error) {
        setStatus('创建失败：' + backupErrorText(error), 'error');
      }
      return;
    }
    const name = button.dataset.name || '';
    if (action === 'verify') {
      setStatus('正在校验 ' + name + '…');
      try {
        const verified = await backupRequest('POST', '/api/v2/backup/verify', { name });
        const summary = verified.attachments || {};
        UI.toast('数据库与附件完整性校验通过');
        await refresh();
        setStatus(
          '完整性校验通过：' + name +
          (summary.included ? '（含 ' + Number(summary.count || 0) + ' 个附件）' : '（仅数据库，旧备份）')
        );
      } catch (error) {
        setStatus('校验失败：' + backupErrorText(error), 'error');
      }
      return;
    }
    if (action === 'restore') {
      if (!desktop) { setStatus('Web 模式不能恢复；请使用 Windows 桌面版。', 'error'); return; }
      const item = list && Array.isArray(list.items) ? list.items.find(entry => entry.name === name) : null;
      if (!item || !item.valid) { setStatus('该备份未通过校验，不能恢复。', 'error'); return; }
      const first = await UI.confirmBox(
        '恢复备份',
        '将用备份 ' + name + ' 覆盖当前数据库和附件目录。当前数据库和旧附件目录会先分别保存为安全副本，恢复失败时自动回滚；备份未包含的附件文件不会保留，恢复操作本身不可撤销。是否继续？',
        '继续',
        'danger'
      );
      if (!first) return;
      const confirmed = await askRestoreWord(name);
      if (!confirmed) return;
      setStatus('正在恢复，请不要关闭窗口…');
      try {
        flush(true);
        await Store.waitForIdle();
        const result = await backupRequest('POST', '/api/v2/backup/restore', { name, confirm: 'RESTORE' });
        const contentText = result.attachments_included
          ? '数据库和 ' + Number(result.attachment_count || 0) + ' 个附件'
          : '数据库（该备份不含附件）';
        UI.toast('恢复成功');
        setStatus(
          '恢复成功（' + contentText + '），正在重新加载。' +
          '数据库安全副本：' + (result.safety_backup || '无') +
          (result.attachment_safety ? '；附件安全副本：' + result.attachment_safety : ''),
          'ok'
        );
        setTimeout(() => location.reload(), 1200);
      } catch (error) {
        const detail = error.data && error.data.detail;
        if (detail && detail.code === 'restore_rollback_failed') {
          setStatus(
            '恢复失败，自动回滚未能全部完成，请勿继续写入，并按文档手工检查安全副本。' +
            (detail.safety_backup ? ' 数据库安全副本：' + detail.safety_backup : '') +
            (detail.attachment_safety ? '；附件安全副本：' + detail.attachment_safety : ''),
            'error'
          );
        } else if (detail && detail.rolled_back) {
          setStatus(
            '恢复失败，已自动回滚数据库和附件到恢复前状态。' +
            (detail.safety_backup ? ' 数据库安全副本：' + detail.safety_backup : '') +
            (detail.attachment_safety ? '；附件安全副本：' + detail.attachment_safety : ''),
            'error'
          );
        } else if (detail && detail.code === 'restore_requires_offline') {
          setStatus(backupErrorText(error), 'error');
        } else {
          setStatus('恢复失败：' + backupErrorText(error) + '。请勿继续写入，并按文档检查安全副本。', 'error');
        }
      }
    }
  });
  await refresh();
};

/* ===================== Attachment maintenance (desktop only) ===================== */
const MT_CATEGORY_LABELS = {
  normal: '正常附件', unreferenced: '孤儿文件', missing: '缺失文件', temporary: '临时文件',
  path_invalid: '路径异常', inaccessible: '无法访问', anomalous: '异常文件',
};
const MT_CATEGORY_ORDER = ['normal', 'unreferenced', 'missing', 'temporary', 'anomalous', 'path_invalid', 'inaccessible'];
const MT_STATE_LABELS = {
  in_progress: '进行中', restoring: '恢复中', recovery_incomplete: '恢复未完成',
  completed: '已完成', completed_with_failures: '部分失败', rolled_back: '已回滚',
  restored: '已恢复', unreadable: '记录无法读取',
};
const MT_HISTORY_LABELS = {
  cleanup: '隔离清理', recover: '恢复未完成操作', restore: '恢复指定操作',
  purge: '清理到期隔离', unknown: '未知操作',
};
const MT_RESULT_LABELS = {
  completed: '完成', nothing_to_clean: '没有可清理项', nothing_to_recover: '没有待恢复操作',
  nothing_to_purge: '没有到期隔离文件', partial_failure: '部分失败', failed: '失败',
  restored: '已恢复', recovery_incomplete: '恢复未完成',
};
const MT_JOB_ACTION_LABELS = {
  scan: '只读扫描', clean: '隔离清理', recover: '恢复未完成操作',
  restore: '恢复指定操作', purge: '清理到期隔离文件', unknown: '未知操作',
};
const MT_JOB_STATE_LABELS = {
  queued: '等待执行', running: '正在执行', succeeded: '操作成功',
  partial_failure: '部分失败', failed: '操作失败', waiting_recovery: '等待人工恢复',
  interrupted: '上次任务异常中断',
};
const MT_JOB_STAGE_LABELS = {
  queued: '等待执行', scanning: '正在扫描', verifying: '正在校验', quarantining: '正在隔离',
  restoring: '正在恢复', purging: '正在清理到期文件', succeeded: '操作成功',
  partial_failure: '部分完成', failed: '操作失败', waiting_recovery: '等待人工恢复',
  interrupted: '任务中断',
};
const mtCount = value => Number(value) || 0;
const mtTime = value => value ? backupTime(value) : '—';
const mtNumber = value => (typeof value === 'number' && isFinite(value) && value >= 0) ? value : null;
const mtCountLabel = value => { const number = mtNumber(value); return number === null ? '—' : String(number); };
const mtIsActiveJob = job => Boolean(job && (job.active === true || job.state === 'queued' || job.state === 'running'));
const mtLocked = state => Boolean(state.starting || state.confirming || mtIsActiveJob(state.job));
const mtJobStateClass = state => state === 'succeeded' ? 'ok' :
  ((state === 'partial_failure' || state === 'failed' || state === 'waiting_recovery' || state === 'interrupted') ? 'bad' : 'warn');
const maintenanceErrorText = error => {
  if (typeof error === 'string' && error) return error;
  return (error && typeof error.message === 'string' && error.message) ? error.message : '桌面桥接调用失败。';
};
const waitForDesktopBridge = async () => {
  if (window.pywebview && window.pywebview.api) return window.pywebview.api;
  await new Promise(resolve => {
    let timer = null;
    const done = () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener('pywebviewready', done);
      resolve();
    };
    window.addEventListener('pywebviewready', done);
    timer = setTimeout(done, 4000);
  });
  return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
};
const maintenanceCall = async (method, ...args) => {
  const api = await waitForDesktopBridge();
  if (!api || typeof api[method] !== 'function') {
    throw new Error('桌面桥接不可用。请通过 Windows 桌面应用打开，并稍后重试。');
  }
  const result = await api[method](...args);
  if (!result || typeof result !== 'object') throw new Error('桌面桥接返回了无效结果。');
  if (!result.ok) {
    const detail = result.error && typeof result.error === 'object' ? result.error : {};
    const error = new Error(typeof detail.message === 'string' && detail.message ? detail.message : '附件维护操作未能完成。');
    error.code = typeof detail.code === 'string' ? detail.code : 'maintenance_failed';
    error.job = result.job && typeof result.job === 'object' ? result.job : null;
    throw error;
  }
  return result;
};
const maintenanceFailureHtml = (failures, limit) => {
  if (!Array.isArray(failures) || !failures.length) return '';
  const max = limit || 5;
  const rows = failures.slice(0, max).map(item => {
    if (typeof item === 'string') return '<li>' + esc(item) + '</li>';
    if (!item || typeof item !== 'object') return '';
    const reason = item.reason || item.failure_reason || item.message || item.reason_code || '未说明原因';
    const where = item.relative_path || item.operation_id || '';
    const code = item.reason_code || item.failure_code || '';
    return '<li>' + (where ? '<span class="maintenance-mono">' + esc(String(where)) + '</span>：' : '') +
      esc(String(reason)) + (code ? '（' + esc(String(code)) + '）' : '') + '</li>';
  }).join('');
  if (!rows) return '';
  return '<ul class="maintenance-failures">' + rows + '</ul>' +
    (failures.length > max ? '<p class="maintenance-hint">仅显示前 ' + max + ' 项，共 ' + failures.length + ' 项。</p>' : '');
};
const askMaintenanceWord = (title, message, word, okLabel) => new Promise(resolve => {
  let done = false;
  const finish = value => { if (!done) { done = true; resolve(value); } };
  const confirmModal = UI.modal({
    title,
    body: '<p>' + esc(message) + '</p><label class="field">请输入 <b>' + esc(word) + '</b> 确认<input id="mtConfirmInput" type="text" autocomplete="off" spellcheck="false"></label>',
    onClose: () => finish(false),
    actions: [
      { label: '取消' },
      { label: okLabel, kind: 'danger', onClick: () => {
        const input = $('#mtConfirmInput', confirmModal.el);
        if (!input || input.value.trim() !== word) {
          if (input) { input.setAttribute('aria-invalid', 'true'); input.focus(); }
          return false;
        }
        finish(true);
      } },
    ],
  });
});
const maintenanceStateTempsHtml = temps => {
  if (!temps || typeof temps !== 'object') {
    return '<p class="maintenance-hint">任务状态临时文件诊断信息不可用。</p>';
  }
  const issues = Array.isArray(temps.issues) ? temps.issues : [];
  const items = Array.isArray(temps.items) ? temps.items : [];
  const issueBlock = issues.length
    ? '<div class="maintenance-warn"><b>匹配项无法安全识别</b><ul class="maintenance-failures">' +
      issues.map(item => '<li>' + esc(String(item)) + '</li>').join('') + '</ul>' +
      (temps.issues_truncated ? '<p class="maintenance-hint">仅显示前 ' + issues.length + ' 项异常。</p>' : '') +
      '</div>'
    : '';
  if (!temps.available) {
    if (issues.length) {
      return issueBlock + '<p class="maintenance-hint">未执行任务状态临时文件诊断，未对任何文件进行处理。</p>';
    }
    if (!temps.directory_exists) {
      return '<p class="maintenance-hint">维护目录尚未创建；未发现可诊断的任务状态临时文件。</p>';
    }
    return '<p class="maintenance-hint">任务状态临时文件诊断暂不可用。</p>';
  }
  const threshold = mtNumber(temps.threshold_seconds);
  const thresholdText = threshold === null ? '设定阈值'
    : (threshold >= 3600 && threshold % 3600 === 0 ? (threshold / 3600) + ' 小时' : threshold + ' 秒');
  const staleCount = mtCount(temps.stale_count);
  const recent = mtCount(temps.recent_count);
  const uncertain = mtCount(temps.uncertain_count);
  let html = '<p class="maintenance-hint">任务状态临时文件（只读诊断）：普通文件 ' + mtCount(temps.total_count) +
    ' 个（' + backupSize(temps.total_bytes) + '）；超过 ' + thresholdText + ' 待检查 ' + staleCount + ' 个（' + backupSize(temps.stale_bytes) + '）' +
    (recent ? '；近期 ' + recent + ' 个（可能正在使用，不判定为残留）' : '') +
    (uncertain ? '；修改时间无法确认 ' + uncertain + ' 个（不判定为残留）' : '') + '。</p>';
  if (mtCount(temps.abnormal_count)) {
    html += '<p class="maintenance-hint maintenance-warn">另有 ' + mtCount(temps.abnormal_count) +
      ' 个匹配命名的非普通或不可读项，仅报告异常，不做处理。</p>';
  }
  html += issueBlock;
  if (staleCount) {
    const staleItems = items.filter(item => item && item.state === 'stale');
    const rows = staleItems.slice(0, 5).map(item => '<li>' + esc(String(item.name || '')) +
      '：大小 ' + backupSize(item.size) + '，修改时间 ' + esc(mtTime(item.modified_at)) + '（待检查）</li>').join('');
    html += '<div class="maintenance-warn"><b>发现超过阈值的任务状态临时文件（待检查）</b>' +
      (rows ? '<ul class="maintenance-failures">' + rows + '</ul>' : '') +
      (staleCount > staleItems.length && rows ? '<p class="maintenance-hint">仅显示前 ' + Math.min(5, staleItems.length) + ' 项，共 ' + staleCount + ' 项待检查。</p>' : '') +
      '<p class="maintenance-hint">这些文件不会被解析为任务记录，不会覆盖正式 job-state.json，也不能据此判断上一次任务成功或失败；诊断不会删除、移动或隔离它们，请人工检查维护目录。</p></div>';
  }
  if (temps.truncated) html += '<p class="maintenance-hint">临时文件列表已截断，仅保留前 ' + items.length + ' 项。</p>';
  html += '<p class="maintenance-hint">仅识别名称符合 .job-state.json.&lt;32位小写十六进制&gt;.tmp 的普通文件；只读元数据，不读取文件内容。</p>';
  return html;
};
const maintenanceOverviewHtml = (overview, jobActive, note) => {
  const noteHtml = note ? '<p class="maintenance-hint maintenance-warn">' + esc(note) + '</p>' : '';
  if (!overview) {
    return '<section class="maintenance-section"><h3>存储信息</h3>' + noteHtml +
      '<p class="maintenance-hint">' + (jobActive ? '后台维护任务正在执行；任务结束后会自动读取存储信息。' : '无法读取维护信息，请点击“刷新状态”重试。') + '</p></section>';
  }
  const q = overview.quarantine || {};
  const rows = [
    ['数据库', overview.database, true],
    ['附件目录', overview.attachment_root, true],
    ['维护目录', overview.maintenance_dir, true],
    ['隔离区', overview.quarantine_dir, true],
    ['附件目录状态', overview.attachment_root_exists ? '已存在' : '不存在（只读扫描会报告缺失，不会自动创建）', false],
    ['临时文件宽限期', String(overview.temp_grace_seconds) + ' 秒', false],
    ['隔离保留期', String(overview.quarantine_retention_days) + ' 天', false],
  ].map(row => '<div><span>' + esc(row[0]) + '</span>' +
    (row[2] ? '<code>' + esc(String(row[1] || '未知')) + '</code>' : '<span>' + esc(String(row[1] || '未知')) + '</span>') + '</div>').join('');
  return '<section class="maintenance-section"><h3>存储信息</h3>' + noteHtml + '<div class="maintenance-info">' + rows + '</div>' +
    '<p class="maintenance-hint">隔离区当前保存 ' + mtCount(q.total_files) + ' 个文件（' + backupSize(q.total_bytes) + '），其中到期可清理 ' +
    mtCount(q.expired_files) + ' 个文件（' + backupSize(q.expired_bytes) + '）。</p>' +
    '<h4>任务状态临时文件诊断</h4>' + maintenanceStateTempsHtml(overview.job_state_temp_files) +
    (jobActive ? '<p class="maintenance-hint">任务执行期间显示的是最近一次读取的信息，任务完成后会自动刷新。</p>' : '') + '</section>';
};
const maintenanceSummaryHtml = (scan, locked, jobActive) => {
  if (!scan) {
    if (jobActive) {
      return '<section class="maintenance-section"><h3>只读扫描</h3><p class="maintenance-hint">后台任务正在执行，暂不显示旧的只读扫描结果；任务完成后会自动刷新或需要重新扫描。</p></section>';
    }
    return '<section class="maintenance-section"><h3>只读扫描</h3><p class="maintenance-hint">尚未在当前会话执行只读扫描。点击“只读扫描”查看附件存储状态，扫描不会修改数据库或文件；上次会话的扫描结果不会提供清理令牌，需要重新扫描。</p></section>';
  }
  const summary = scan.summary || {};
  const categories = summary.categories || {};
  const cards = MT_CATEGORY_ORDER.map(key => {
    const category = categories[key] || {};
    return '<div class="maintenance-card"><span>' + esc(MT_CATEGORY_LABELS[key] || key) + '</span><b>' + mtCount(category.count) + ' 个</b><small>' + backupSize(category.bytes) + '</small></div>';
  }).join('');
  const issues = Array.isArray(scan.issues) ? scan.issues : [];
  const issueRows = issues.slice(0, 200).map(issue => {
    const size = issue.size === null || issue.size === undefined ? '' : '大小：' + backupSize(issue.size);
    const expected = issue.expected_size === null || issue.expected_size === undefined ? '' : '期望大小：' + backupSize(issue.expected_size);
    const ids = Array.isArray(issue.attachment_ids) && issue.attachment_ids.length
      ? '附件记录：' + issue.attachment_ids.slice(0, 3).join('、') + (issue.attachment_ids.length > 3 ? ' 等' : '') : '';
    const meta = [size, expected, ids].filter(Boolean).join(' · ');
    return '<div class="maintenance-item"><div class="maintenance-item-main"><b>' +
      esc((MT_CATEGORY_LABELS[issue.category] || issue.category || '异常')) + ' · ' + esc(issue.relative_path || '(无路径)') + '</b>' +
      '<span>' + esc(issue.reason || issue.reason_code || '未说明原因') + '</span>' +
      (meta ? '<span class="maintenance-meta">' + esc(meta) + '</span>' : '') + '</div></div>';
  }).join('');
  const issuesBlock = '<h4>异常项目与原因（' + issues.length + '）</h4>' +
    (issues.length
      ? '<div class="maintenance-list">' + issueRows + '</div>' + (issues.length > 200 ? '<p class="maintenance-hint">仅显示前 200 项，共 ' + issues.length + ' 项。</p>' : '')
      : '<p class="maintenance-hint">未发现异常项目。</p>');
  const preview = scan.cleanup_preview || {};
  const eligible = Array.isArray(preview.eligible) ? preview.eligible : [];
  const previewRows = eligible.slice(0, 100).map(item => '<div class="maintenance-item"><div class="maintenance-item-main"><b>' +
    esc(item.relative_path || '(无路径)') + '</b><span>' + esc(item.reason || item.reason_code || '可清理') + '</span>' +
    '<span class="maintenance-meta">大小：' + backupSize(item.size) + '</span></div></div>').join('');
  const pending = Boolean(scan.pending_recovery);
  const cleanDisabled = locked || pending || mtCount(preview.eligible_count) === 0 || !preview.confirmation_token;
  const previewBlock = '<h4>清理预览</h4><p class="maintenance-hint">可清理候选：' + mtCount(preview.eligible_count) + ' 个文件（' + backupSize(preview.eligible_bytes) + '）。候选仅包含无数据库记录的孤儿文件和超过宽限期的临时文件。</p>' +
    (previewRows
      ? '<div class="maintenance-list">' + previewRows + '</div>' + (eligible.length > 100 ? '<p class="maintenance-hint">仅显示前 100 项，共 ' + eligible.length + ' 项。</p>' : '')
      : '<p class="maintenance-hint">没有可清理的孤儿文件或到期临时文件。</p>') +
    '<div class="maintenance-toolbar"><button class="btn danger" data-mt="clean" ' + (cleanDisabled ? 'disabled' : '') + '>隔离可清理文件…</button></div>' +
    '<p class="maintenance-hint">隔离只会把文件移入隔离区，不会直接永久删除。点击后需要再次确认并输入 CLEAN；执行前会在数据库写入闸门和独占锁内重新扫描并校验本次扫描的确认令牌，若状态已变化将拒绝执行，请重新扫描。</p>';
  return '<section class="maintenance-section"><h3>只读扫描</h3>' +
    '<p class="maintenance-hint">扫描时间：' + esc(mtTime(scan.scanned_at)) + ' · 数据库附件记录：' + mtCount(summary.records) +
    ' · 扫描文件：' + mtCount(summary.files) + ' · 占用：' + backupSize(summary.bytes) + '</p>' +
    '<div class="maintenance-grid">' + cards + '</div>' + issuesBlock + previewBlock +
    (pending ? '<p class="maintenance-hint maintenance-warn">存在未完成的维护操作，恢复前不会执行隔离清理。</p>' : '') +
    '</section>';
};
const maintenanceActionsHtml = state => {
  const overview = state.overview || {};
  const scan = state.scan || {};
  const q = overview.quarantine || scan.quarantine || {};
  const overviewPending = Array.isArray(overview.pending_operations) ? overview.pending_operations.length : 0;
  const scanPending = Array.isArray(scan.pending_operations) ? scan.pending_operations.length : 0;
  const pendingCount = Math.max(overviewPending, scanPending);
  const jobPending = Boolean(state.job && state.job.pending_recovery);
  const hasPending = Boolean(overview.pending_recovery || scan.pending_recovery || pendingCount > 0 || jobPending);
  const expiredFiles = mtCount(q.expired_files);
  const busy = mtLocked(state);
  return '<section class="maintenance-section"><h3>维护操作</h3>' +
    '<p class="maintenance-hint">所有维护操作仅在 Windows 桌面应用内通过本机桥接执行，不会自动清理。操作前会重新读取状态，执行时保留数据库写入闸门与独占锁；失败或中断时保留现场和维护日志。</p>' +
    '<div class="maintenance-toolbar">' +
    '<button class="btn" data-mt="recover" ' + (busy || !hasPending ? 'disabled' : '') + '>恢复未完成操作…</button>' +
    '<button class="btn danger" data-mt="purge" ' + (busy || hasPending || expiredFiles === 0 ? 'disabled' : '') + '>清理到期隔离文件…</button>' +
    '</div>' +
    '<p class="maintenance-hint">待恢复操作：' + pendingCount + ' 个；隔离区到期可清理文件：' + expiredFiles + ' 个（' + backupSize(q.expired_bytes) + '）。到期清理会永久删除隔离区内超过保留期的文件且无法撤销，需要输入 PURGE-EXPIRED。</p>' +
    (hasPending ? '<p class="maintenance-hint maintenance-warn">检测到未完成或无法读取的维护操作，请先恢复；在恢复前不能执行隔离清理或到期隔离清理。</p>' : '') +
    '</section>';
};
const maintenanceOperationsHtml = state => {
  const overview = state.overview || {};
  const operations = Array.isArray(overview.operations) ? overview.operations : [];
  const busy = mtLocked(state);
  const rows = operations.map(operation => {
    const id = String(operation.operation_id || '');
    const stateLabel = MT_STATE_LABELS[operation.state] || operation.state || '未知状态';
    const stateClass = operation.state === 'completed' || operation.state === 'restored' || operation.state === 'rolled_back'
      ? 'ok' : ((operation.state === 'in_progress' || operation.state === 'restoring') ? 'warn' : 'bad');
    const meta = [
      '创建：' + mtTime(operation.created_at), '更新：' + mtTime(operation.updated_at),
      '隔离到期：' + mtTime(operation.quarantine_until),
      '目标 ' + mtCount(operation.target_count) + ' · 隔离中 ' + mtCount(operation.quarantined_count) +
      ' · 已恢复 ' + mtCount(operation.restored_count) + ' · 已删除 ' + mtCount(operation.deleted_count) +
      ' · 失败 ' + mtCount(operation.failed_count),
    ].join(' · ');
    const failures = maintenanceFailureHtml((operation.failure_reasons || []).map(reason => ({ reason })), 5);
    const button = operation.can_restore
      ? '<button class="btn" data-mt="restore" data-op="' + esc(id) + '" ' + (busy ? 'disabled' : '') + '>恢复此操作…</button>' : '';
    return '<div class="maintenance-item"><div class="maintenance-item-main"><b>操作 ' + esc(id) +
      ' <span class="maintenance-badge ' + stateClass + '">' + esc(stateLabel) + '</span></b>' +
      '<span class="maintenance-meta">' + esc(meta) + '</span>' + failures + '</div>' +
      (button ? '<div class="maintenance-item-actions">' + button + '</div>' : '') + '</div>';
  }).join('');
  const manual = '<div class="maintenance-manual"><label class="field"><span>按操作编号恢复</span>' +
    '<input id="mtRestoreId" type="text" autocomplete="off" spellcheck="false" placeholder="输入操作编号" ' + (busy ? 'disabled' : '') + '></label>' +
    '<button class="btn" data-mt="restore-input" ' + (busy ? 'disabled' : '') + '>恢复指定操作…</button></div>';
  return '<section class="maintenance-section"><h3>维护操作记录</h3>' +
    (overview.operations_truncated ? '<p class="maintenance-hint">仅显示最近 ' + operations.length + ' 条，共 ' + mtCount(overview.operations_total) + ' 条。</p>' : '') +
    (operations.length ? '<div class="maintenance-list">' + rows + '</div>' : '<p class="maintenance-hint">暂无维护操作记录。</p>') +
    manual + '<p class="maintenance-hint">恢复会把该操作已隔离的文件按记录的原始路径移回；已完成的操作恢复后会标记为已恢复，不会重复恢复。输入 RESTORE 确认。</p></section>';
};
const maintenanceHistoryHtml = overview => {
  const history = overview && Array.isArray(overview.history) ? overview.history : [];
  const issues = overview && Array.isArray(overview.history_issues) ? overview.history_issues : [];
  const rows = history.map(item => {
    const action = MT_HISTORY_LABELS[item.action] || item.action || '未知操作';
    const ids = Array.isArray(item.operation_ids) && item.operation_ids.length
      ? ' · 操作：' + item.operation_ids.map(id => esc(String(id))).join('、') : '';
    const failures = maintenanceFailureHtml(item.failures, 3);
    return '<div class="maintenance-item"><div class="maintenance-item-main"><b>' + esc(action) + ' · ' +
      esc(MT_RESULT_LABELS[item.result] || item.result || '未知结果') + '</b>' +
      '<span class="maintenance-meta">' + esc(mtTime(item.timestamp)) + ' · 目标 ' + mtCount(item.target_count) +
      ' · 失败 ' + mtCount(item.failure_count) + ' · 待恢复：' + (item.pending_recovery ? '是' : '否') + ids + '</span>' +
      failures + '</div></div>';
  }).join('');
  return '<section class="maintenance-section"><h3>维护操作历史</h3>' +
    (issues.length ? '<p class="maintenance-hint maintenance-warn">' + issues.map(esc).join(' ') + '</p>' : '') +
    (rows ? '<div class="maintenance-list">' + rows + '</div>' : '<p class="maintenance-hint">暂无维护操作历史。</p>') +
    ((overview && overview.history_truncated) ? '<p class="maintenance-hint">仅显示最近 ' + history.length + ' 条历史记录。</p>' : '') +
    '</section>';
};
const maintenanceJobHtml = state => {
  const job = state.job;
  if (!job) return '';
  const active = mtIsActiveJob(job);
  const actionLabel = MT_JOB_ACTION_LABELS[job.action] || job.action || '附件维护';
  const stateLabel = MT_JOB_STATE_LABELS[job.state] || job.state || '未知状态';
  const stageLabel = MT_JOB_STAGE_LABELS[job.stage] || job.stage || stateLabel;
  const stateClass = mtJobStateClass(job.state);
  const unknownResult = Boolean(job.result_unknown) || job.state === 'interrupted';
  const unknownBadge = unknownResult ? ' <span class="maintenance-badge warn">结果未知</span>' : '';
  const total = mtNumber(job.total_count);
  const processed = mtNumber(job.processed_count);
  let progress;
  if (unknownResult) {
    progress = '结果未知：不展示成功数量、已处理数量或进度百分比。';
  } else if (active) {
    if (total !== null && processed !== null) {
      progress = '已处理 ' + processed + ' / 总数量 ' + total + ' 项（后端阶段状态）。';
    } else if (total !== null) {
      progress = '总数量 ' + total + ' 项；当前阶段不提供已处理数量，不计算百分比。';
    } else {
      progress = '当前阶段不提供精确进度计数，不计算百分比。';
    }
  } else {
    progress = '已处理 ' + mtCountLabel(job.processed_count) + (total !== null ? ' / ' + total : '') +
      ' 项；成功处理 ' + mtCountLabel(job.succeeded_count) + ' 项；跳过 ' + mtCountLabel(job.skipped_count) +
      ' 项；失败 ' + mtCountLabel(job.failed_count) + ' 项。';
  }
  const meta = [];
  if (job.created_at) meta.push('创建：' + mtTime(job.created_at));
  if (job.updated_at) meta.push('更新：' + mtTime(job.updated_at));
  if (job.started_at) meta.push('开始：' + mtTime(job.started_at));
  if (job.finished_at) meta.push('结束：' + mtTime(job.finished_at));
  if (job.operation_id) meta.push('操作编号：' + job.operation_id);
  if (job.previous_run) meta.push('来自上次运行记录');
  const details = [];
  const result = !unknownResult && job.result && typeof job.result === 'object' ? job.result : null;
  const resultSummary = !unknownResult && !result && job.result_summary && typeof job.result_summary === 'object' ? job.result_summary : null;
  if (result) {
    if (job.action === 'scan') {
      const summary = result.summary || {};
      const preview = result.cleanup_preview || {};
      details.push('数据库附件记录 ' + mtCount(summary.records) + ' 个');
      details.push('检查文件 ' + mtCount(summary.files) + ' 个');
      details.push('占用 ' + backupSize(summary.bytes));
      details.push('可清理候选 ' + mtCount(preview.eligible_count) + ' 个');
    } else if (job.action === 'clean') {
      details.push('已隔离 ' + mtCount(result.quarantined_count) + ' 个文件');
      details.push('隔离大小 ' + backupSize(result.quarantined_bytes));
      if (result.quarantine_until) details.push('隔离到期：' + mtTime(result.quarantine_until));
      if (result.status === 'nothing_to_clean') details.push('没有符合条件的可清理文件');
    } else if (job.action === 'recover') {
      const operations = Array.isArray(result.operations) ? result.operations.length : 0;
      const errors = Array.isArray(result.errors) ? result.errors.length : 0;
      details.push('处理操作 ' + operations + ' 个');
      details.push('错误 ' + errors + ' 项');
    } else if (job.action === 'restore') {
      if (result.mode) details.push('结果类型：' + (MT_STATE_LABELS[result.mode] || result.mode));
      const targets = Array.isArray(result.targets) ? result.targets.length : 0;
      details.push('目标 ' + targets + ' 项');
    } else if (job.action === 'purge') {
      details.push('已永久删除 ' + mtCount(result.deleted_count) + ' 个文件');
      details.push('释放大小 ' + backupSize(result.deleted_bytes));
    }
  } else if (resultSummary) {
    const status = resultSummary.status || '';
    if (job.action === 'scan') {
      details.push('数据库附件记录 ' + mtCountLabel(resultSummary.records) + ' 个');
      details.push('检查文件 ' + mtCountLabel(resultSummary.files) + ' 个');
      if (mtNumber(resultSummary.bytes) !== null) details.push('占用 ' + backupSize(resultSummary.bytes));
      details.push('可清理候选 ' + mtCountLabel(resultSummary.eligible_count) + ' 个');
      if (mtNumber(resultSummary.eligible_bytes) !== null) details.push('候选占用 ' + backupSize(resultSummary.eligible_bytes));
    } else if (job.action === 'clean') {
      details.push('已隔离 ' + mtCountLabel(resultSummary.quarantined_count) + ' 个文件');
      if (mtNumber(resultSummary.quarantined_bytes) !== null) details.push('隔离大小 ' + backupSize(resultSummary.quarantined_bytes));
      if (resultSummary.quarantine_until) details.push('隔离到期：' + mtTime(resultSummary.quarantine_until));
      if (status === 'nothing_to_clean') details.push('没有符合条件的可清理文件');
    } else if (job.action === 'recover') {
      details.push('处理操作 ' + mtCountLabel(resultSummary.operations_count) + ' 个');
      details.push('错误 ' + mtCountLabel(resultSummary.error_count) + ' 项');
    } else if (job.action === 'restore') {
      if (resultSummary.mode) details.push('结果类型：' + (MT_STATE_LABELS[resultSummary.mode] || resultSummary.mode));
      details.push('目标 ' + mtCountLabel(resultSummary.target_count) + ' 项');
    } else if (job.action === 'purge') {
      details.push('已永久删除 ' + mtCountLabel(resultSummary.deleted_count) + ' 个文件');
      if (mtNumber(resultSummary.deleted_bytes) !== null) details.push('释放大小 ' + backupSize(resultSummary.deleted_bytes));
    }
  }
  const unknownNotice = unknownResult
    ? '<div class="maintenance-warn"><b>' + (job.state === 'interrupted' ? '上次任务异常中断，结果未知' : '结果未知') + '</b>：' +
      (job.state === 'interrupted'
        ? '上一次附件维护任务可能在执行期间中断，未自动重新执行任何操作。'
        : '该维护任务的最终结果无法确认，未自动重新执行任何操作。') +
      '请先检查下方维护操作记录和维护操作历史，确认是否存在待恢复操作；如需继续，请手动只读扫描并重新确认当前状态。' +
      (job.error && job.error.code === 'job_record_unreadable' ? '任务状态记录无法读取，详情见应用日志。' : '') +
      '</div>'
    : '';
  const failures = maintenanceFailureHtml(job.failures, 5);
  const pending = job.pending_recovery
    ? '<div class="maintenance-warn"><b>需要人工恢复</b>：仍有待恢复的附件维护操作。请先恢复并重新扫描，不要继续隔离清理或到期隔离清理。' +
      (active ? '' : '<div class="maintenance-toolbar"><button class="btn" data-mt="recover" ' + (mtLocked(state) ? 'disabled' : '') + '>恢复待处理操作…</button></div>') +
      '</div>'
    : '';
  return '<section class="maintenance-section maintenance-job"><h3>后台任务 <span class="maintenance-badge ' + stateClass + '">' + esc(stateLabel) + '</span>' + unknownBadge + '</h3>' +
    '<p class="maintenance-hint">动作：' + esc(actionLabel) + ' · 当前阶段：' + esc(stageLabel) + '</p>' +
    '<p class="maintenance-progress">' + esc(progress) + '</p>' +
    unknownNotice +
    (meta.length ? '<p class="maintenance-meta">' + esc(meta.join(' · ')) + '</p>' : '') +
    (details.length ? '<p class="maintenance-hint">' + esc(details.join(' · ')) + '</p>' : '') +
    pending +
    (failures ? '<h4>' + (unknownResult ? '已记录的问题' : '失败原因（' + mtCountLabel(job.failed_count) + ' 项）') + '</h4>' + failures : '') +
    (active
      ? '<p class="maintenance-hint">任务由桌面后端在后台线程中执行；关闭此弹窗或刷新页面不会取消任务，再次打开可恢复显示。关闭应用时会等待任务结束，不会强制终止。</p>'
      : (job.state === 'waiting_recovery' ? '<p class="maintenance-hint maintenance-warn">状态为等待人工恢复：请查看失败原因并先处理待恢复操作。</p>' : '')) +
    '</section>';
};
const maintenanceDialogHtml = state => {
  const locked = mtLocked(state);
  const jobActive = mtIsActiveJob(state.job) || state.starting;
  const toolbar = '<div class="maintenance-toolbar">' +
    '<button class="btn primary" data-mt="scan" ' + (locked ? 'disabled' : '') + '>只读扫描</button>' +
    '<button class="btn" data-mt="refresh" ' + (locked ? 'disabled' : '') + '>刷新状态</button>' +
    '<span class="maintenance-hint">只读扫描不会修改数据库或文件；所有维护操作不会自动执行。后台任务关闭弹窗后继续运行。</span></div>';
  const status = '<div id="mtStatus" class="maintenance-status ' + (state.statusKind || '') + '" role="status" aria-live="polite">' + esc(state.status || '') + '</div>';
  return toolbar + status + maintenanceJobHtml(state) +
    maintenanceOverviewHtml(state.overview, jobActive, state.overviewNote || '') +
    maintenanceSummaryHtml(state.scan, locked, jobActive) +
    maintenanceActionsHtml(state) + maintenanceOperationsHtml(state) + maintenanceHistoryHtml(state.overview);
};
const openAttachmentMaintenance = async () => {
  if (document.documentElement.dataset.desktop !== '1') {
    UI.modal({
      title: '附件维护',
      body: '<p>附件维护仅在 Windows 桌面应用中可用。</p><p class="maintenance-hint">它通过本机桌面桥接读取附件存储并执行维护，不会通过网页 HTTP 接口暴露本地文件操作。Web 模式不会触发扫描、清理或恢复。</p>',
      actions: [{ label: '关闭' }],
    });
    return;
  }
  const state = {
    overview: null, scan: null, job: null, starting: false, confirming: false,
    status: '正在读取维护信息…', statusKind: '', overviewNote: '', closed: false,
  };
  let pollToken = 0;
  let pollTimer = null;
  const stopPolling = () => {
    pollToken += 1;
    if (pollTimer !== null) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  };
  const modal = UI.modal({
    title: '附件维护',
    body: '<div class="maintenance-root"></div>',
    actions: [{ label: '关闭' }],
    onClose: () => { state.closed = true; stopPolling(); },
  });
  const root = $('.maintenance-root', modal.el);
  const render = () => { if (!state.closed && root) root.innerHTML = maintenanceDialogHtml(state); };
  const setStatus = (text, kind) => { state.status = text; state.statusKind = kind || ''; render(); };
  const scanStatusText = job => {
    const result = job.result && typeof job.result === 'object' ? job.result : null;
    const summary = job.result_summary && typeof job.result_summary === 'object' ? job.result_summary : null;
    if (result) {
      const scanSummary = result.summary || {};
      const preview = result.cleanup_preview || {};
      return (job.message || '只读扫描完成。') + ' 数据库附件记录 ' + mtCountLabel(scanSummary.records) +
        ' 个，可清理候选 ' + mtCountLabel(preview.eligible_count) + ' 个。';
    }
    if (summary) {
      return (job.message || '只读扫描完成。') + ' 数据库附件记录 ' + mtCountLabel(summary.records) +
        ' 个，可清理候选 ' + mtCountLabel(summary.eligible_count) + ' 个。';
    }
    return job.message || '只读扫描完成；请重新执行只读扫描查看当前存储详情。';
  };
  const applyTerminalState = job => {
    stopPolling();
    state.starting = false;
    state.confirming = false;
    state.job = job;
    state.scan = (job && job.action === 'scan' && job.state === 'succeeded' && job.result) ? job.result : null;
    if (!job) return;
    if (job.result_unknown || job.state === 'interrupted') {
      state.status = job.message || '维护任务最终结果未知；请检查维护日志和待恢复操作后重新扫描。';
      state.statusKind = 'error';
    } else if (job.state === 'succeeded') {
      state.status = job.action === 'scan' ? scanStatusText(job) : (job.message || '维护任务完成。');
      state.statusKind = 'ok';
    } else if (job.state === 'partial_failure') {
      state.status = job.message || '维护任务部分完成，存在失败项。';
      state.statusKind = 'error';
    } else if (job.state === 'waiting_recovery') {
      state.status = job.message || '维护任务未完全完成，存在待恢复操作。';
      state.statusKind = 'error';
    } else {
      state.status = job.message || '维护任务失败。';
      state.statusKind = 'error';
    }
  };
  const loadOverview = async initial => {
    if (state.closed) return false;
    try {
      const res = await maintenanceCall('attachment_maintenance_overview');
      if (state.closed) return false;
      state.overview = res.overview || null;
      state.overviewNote = '';
      if (initial && !state.job) {
        state.status = '已读取基本信息。点击“只读扫描”查看附件存储状态。';
        state.statusKind = '';
      } else if (!initial && !state.job) {
        state.status = '维护状态已刷新。';
        state.statusKind = '';
      }
      render();
      return true;
    } catch (error) {
      if (state.closed) return false;
      if (error.job && mtIsActiveJob(error.job)) {
        adoptJob(error.job);
        return false;
      }
      state.overviewNote = (initial ? '读取维护信息失败：' : '刷新维护状态失败：') + maintenanceErrorText(error);
      if (initial && !state.job) {
        state.status = state.overviewNote;
        state.statusKind = 'error';
      }
      render();
      return false;
    }
  };
  const schedulePoll = (jobId, delay) => {
    if (pollTimer !== null) clearTimeout(pollTimer);
    const token = pollToken;
    pollTimer = setTimeout(async () => {
      pollTimer = null;
      if (state.closed || token !== pollToken) return;
      try {
        const res = await maintenanceCall('attachment_maintenance_job_status', jobId);
        if (state.closed || token !== pollToken) return;
        const job = res.job || null;
        if (!job) {
          state.job = null;
          state.starting = false;
          state.status = '无法读取后台任务状态：任务记录不存在，桌面后端可能已重启。请刷新维护信息并检查待恢复操作。';
          state.statusKind = 'error';
          render();
          return;
        }
        if (mtIsActiveJob(job)) {
          state.job = job;
          state.starting = false;
          state.status = job.message || '附件维护任务正在执行。';
          state.statusKind = '';
          render();
          schedulePoll(job.job_id, 350);
          return;
        }
        await handleTerminal(job);
      } catch (error) {
        if (state.closed || token !== pollToken) return;
        if (error.job && mtIsActiveJob(error.job)) {
          state.job = error.job;
          state.starting = false;
          state.status = error.code === 'job_not_found' ? (error.job.message || '正在读取后台任务状态。') : (error.message || '已有附件维护任务正在执行。');
          state.statusKind = '';
          render();
          schedulePoll(error.job.job_id, 350);
          return;
        }
        if (error.code === 'job_not_found' && error.job) {
          await handleTerminal(error.job);
          return;
        }
        if (error.code === 'job_not_found') {
          stopPolling();
          state.job = null;
          state.starting = false;
          state.confirming = false;
          state.status = '无法读取后台任务状态：任务记录不存在，桌面后端可能已重启。请刷新维护信息并检查待恢复操作。';
          state.statusKind = 'error';
          render();
          return;
        }
        state.status = '读取后台任务状态暂时失败：' + maintenanceErrorText(error) +
          ' 任务可能仍在后台执行，将稍后重试；不会假设任务已取消。';
        state.statusKind = 'error';
        render();
        schedulePoll(jobId, 1000);
      }
    }, delay);
  };
  const handleTerminal = async job => {
    stopPolling();
    applyTerminalState(job);
    render();
    if (state.closed) return;
    await loadOverview(false);
    if (!state.closed) render();
  };
  const adoptJob = job => {
    if (!job) return;
    state.job = job;
    state.starting = false;
    state.confirming = false;
    if (mtIsActiveJob(job)) {
      stopPolling();
      state.status = job.message || '附件维护任务正在执行。';
      state.statusKind = '';
      render();
      schedulePoll(job.job_id, 300);
    } else {
      handleTerminal(job);
    }
  };
  const startJob = async (action, method, ...args) => {
    if (state.closed || mtLocked(state)) return;
    stopPolling();
    state.starting = true;
    state.job = null;
    state.scan = null;
    state.overviewNote = '';
    state.status = '正在提交维护任务…';
    state.statusKind = '';
    render();
    try {
      const res = await maintenanceCall(method, ...args);
      if (state.closed) return;
      state.starting = false;
      const job = res.job || null;
      if (!job) {
        state.status = '桌面桥接未返回任务状态，请稍后刷新维护信息查看结果。';
        state.statusKind = 'error';
        render();
        return;
      }
      if (!mtIsActiveJob(job)) {
        await handleTerminal(job);
        return;
      }
      state.job = job;
      state.status = job.message || '附件维护任务已提交。';
      state.statusKind = '';
      render();
      schedulePoll(job.job_id, 250);
    } catch (error) {
      if (state.closed) return;
      state.starting = false;
      const job = error.job || null;
      if (job) {
        state.job = job;
        if (mtIsActiveJob(job)) {
          state.status = error.message || '已有附件维护任务正在执行，正在读取其状态。';
          state.statusKind = '';
          render();
          schedulePoll(job.job_id, 250);
        } else {
          await handleTerminal(job);
        }
        return;
      }
      state.job = null;
      state.status = '无法开始维护任务：' + maintenanceErrorText(error);
      state.statusKind = 'error';
      render();
    }
  };
  const refreshOverview = async initial => {
    if (mtLocked(state)) return;
    if (!initial) {
      state.status = '正在刷新维护状态…';
      state.statusKind = '';
    }
    state.overviewNote = '';
    render();
    await loadOverview(Boolean(initial));
  };
  const initialize = async () => {
    try {
      const res = await maintenanceCall('attachment_maintenance_job_status');
      if (state.closed) return;
      const job = res.job || null;
      if (job) {
        state.job = job;
        if (mtIsActiveJob(job)) {
          state.status = job.message || '附件维护任务正在执行。';
          state.statusKind = '';
          render();
          schedulePoll(job.job_id, 250);
          return;
        }
        applyTerminalState(job);
        render();
      }
    } catch (error) {
      if (state.closed) return;
      state.status = '读取后台任务状态失败：' + maintenanceErrorText(error);
      state.statusKind = 'error';
      render();
      return;
    }
    if (!state.job || !mtIsActiveJob(state.job)) await loadOverview(true);
  };
  const handleMaintenanceAction = async (action, button) => {
    if (state.closed) return;
    if (action === 'refresh') {
      if (mtLocked(state)) return;
      await refreshOverview(false);
      return;
    }
    if (action === 'scan') {
      if (mtLocked(state)) return;
      await startJob('scan', 'attachment_maintenance_scan');
      return;
    }
    if (mtLocked(state)) return;
    if (action === 'clean') {
      const preview = state.scan && state.scan.cleanup_preview ? state.scan.cleanup_preview : null;
      const token = preview && preview.confirmation_token;
      const pending = Boolean((state.overview && state.overview.pending_recovery) ||
        (state.scan && state.scan.pending_recovery) || (state.job && state.job.pending_recovery));
      if (pending) { setStatus('存在未完成的维护操作，请先恢复后再隔离清理。', 'error'); return; }
      if (!token || mtCount(preview.eligible_count) === 0) { setStatus('请先执行只读扫描，并确认存在可清理候选。', 'error'); return; }
      const count = mtCount(preview.eligible_count);
      const bytes = preview.eligible_bytes;
      const retention = (state.overview && state.overview.quarantine_retention_days) || (state.scan && state.scan.quarantine_retention_days) || '?';
      state.confirming = true;
      render();
      let proceed = false;
      try {
        const ok = await UI.confirmBox(
          '隔离孤儿文件',
          '即将把清理预览中的 ' + count + ' 个文件（' + backupSize(bytes) + '）移入隔离区，不会立即永久删除。隔离文件默认保留 ' + retention + ' 天，可在维护操作记录中恢复。执行前会在数据库写入闸门和独占锁内重新扫描，并校验本次扫描的确认令牌；若状态已变化将拒绝执行。是否继续？',
          '继续',
          'danger'
        );
        if (!ok) return;
        const wordOk = await askMaintenanceWord('再次确认隔离清理', '请输入 CLEAN，确认把上述 ' + count + ' 个可清理文件移入隔离区。', 'CLEAN', '确认隔离');
        if (!wordOk) return;
        proceed = true;
      } finally {
        state.confirming = false;
        if (!state.closed) render();
      }
      if (!proceed || state.closed || mtLocked(state)) return;
      await startJob('clean', 'attachment_maintenance_clean', token, 'CLEAN');
      return;
    }
    if (action === 'recover') {
      const pending = Boolean((state.overview && state.overview.pending_recovery) ||
        (state.scan && state.scan.pending_recovery) || (state.job && state.job.pending_recovery));
      if (!pending) { setStatus('没有待恢复的未完成维护操作。', ''); return; }
      state.confirming = true;
      render();
      let proceed = false;
      try {
        const ok = await UI.confirmBox(
          '恢复未完成操作',
          '将重新读取附件维护日志，并尝试恢复中断的隔离清理操作，把已移入隔离区的文件移回原位置。执行时会持有数据库写入闸门与独占锁；失败会保留现场并显示原因。是否继续？',
          '继续',
          'primary'
        );
        if (!ok) return;
        const wordOk = await askMaintenanceWord('再次确认恢复', '请输入 RECOVER，确认恢复未完成的附件维护操作。', 'RECOVER', '确认恢复');
        if (!wordOk) return;
        proceed = true;
      } finally {
        state.confirming = false;
        if (!state.closed) render();
      }
      if (!proceed || state.closed || mtLocked(state)) return;
      await startJob('recover', 'attachment_maintenance_recover', 'RECOVER');
      return;
    }
    if (action === 'restore' || action === 'restore-input') {
      let operationId = action === 'restore' ? (button.dataset.op || '') : '';
      if (action === 'restore-input') {
        const input = $('#mtRestoreId', root);
        operationId = input ? input.value.trim() : '';
      }
      if (!/^[0-9A-Za-z_-]{1,80}$/.test(operationId)) {
        setStatus('操作编号格式无效。请输入维护操作记录中的操作编号。', 'error');
        return;
      }
      state.confirming = true;
      render();
      let proceed = false;
      try {
        const ok = await UI.confirmBox(
          '恢复指定操作',
          '将把操作 ' + operationId + ' 隔离的文件移回原位置（恢复后会标记为已恢复，不能再次重复恢复）。执行时会重新读取维护日志并持有数据库写入闸门与独占锁；若原位置已有文件或校验失败，将保留现场并显示原因。是否继续？',
          '继续',
          'primary'
        );
        if (!ok) return;
        const wordOk = await askMaintenanceWord('再次确认恢复', '请输入 RESTORE，确认恢复操作 ' + operationId + ' 的隔离文件。', 'RESTORE', '确认恢复');
        if (!wordOk) return;
        proceed = true;
      } finally {
        state.confirming = false;
        if (!state.closed) render();
      }
      if (!proceed || state.closed || mtLocked(state)) return;
      await startJob('restore', 'attachment_maintenance_restore', operationId, 'RESTORE');
      return;
    }
    if (action === 'purge') {
      const overview = state.overview || {};
      const q = overview.quarantine || {};
      const pending = Boolean(overview.pending_recovery || (state.scan && state.scan.pending_recovery) ||
        (state.job && state.job.pending_recovery));
      if (pending) { setStatus('存在待恢复的维护操作，请先恢复后再清理到期隔离文件。', 'error'); return; }
      const count = mtCount(q.expired_files);
      if (count === 0) { setStatus('当前没有到期的隔离文件可清理。', ''); return; }
      const bytes = q.expired_bytes;
      state.confirming = true;
      render();
      let proceed = false;
      try {
        const ok = await UI.confirmBox(
          '清理到期隔离文件',
          '将永久删除隔离区中已超过保留期的 ' + count + ' 个文件（' + backupSize(bytes) + '），删除后无法恢复。执行前会校验隔离文件并重新读取维护日志；存在未完成操作、无法读取的记录、路径异常或校验不符时会停止或保留该文件。是否继续？',
          '继续',
          'danger'
        );
        if (!ok) return;
        const wordOk = await askMaintenanceWord('再次确认永久删除', '请输入 PURGE-EXPIRED，确认永久删除已到期的隔离文件。', 'PURGE-EXPIRED', '确认清理');
        if (!wordOk) return;
        proceed = true;
      } finally {
        state.confirming = false;
        if (!state.closed) render();
      }
      if (!proceed || state.closed || mtLocked(state)) return;
      await startJob('purge', 'attachment_maintenance_purge', 'PURGE-EXPIRED');
      return;
    }
  };
  root.addEventListener('click', event => {
    const button = event.target.closest('[data-mt]');
    if (!button || button.disabled) return;
    handleMaintenanceAction(button.dataset.mt, button).catch(error => {
      if (state.closed) return;
      if (!mtIsActiveJob(state.job)) {
        state.starting = false;
        state.confirming = false;
      }
      state.status = '附件维护操作失败：' + maintenanceErrorText(error) +
        (mtIsActiveJob(state.job) ? ' 后台任务可能仍在执行，请稍后刷新状态。' : '');
      state.statusKind = 'error';
      render();
    });
  });
  await initialize();
};

function openWorkspaceSettings() {
  const body = document.createElement('div');
  body.className = 'workspace-settings';
  body.innerHTML = `<nav class="settings-nav" aria-label="设置分组">
    <button data-group="appearance">外观</button><button data-group="editor">编辑体验</button>
    <button data-group="data">数据管理</button><button data-group="attachments">附件维护</button><button data-group="about">关于</button>
    </nav><section class="settings-panel"></section>`;
  const panel = $('.settings-panel', body);
  const dialog = UI.modal({ title: '设置与数据', body });
  let group = 'appearance';
  const row = (title, description, action, label) => `<div class="settings-row"><div><b>${title}</b><p>${description}</p></div>${action ? `<button class="btn" data-action="${action}">${label}</button>` : ''}</div>`;
  const draw = () => {
    $$('[data-group]', body).forEach(b => { b.classList.toggle('active', b.dataset.group === group); b.setAttribute('aria-current', b.dataset.group === group ? 'true' : 'false'); });
    const sections = {
      appearance: `<h3>外观</h3>${row('颜色主题', `当前为${D.ui.theme === 'system' ? '跟随系统' : D.ui.theme === 'dark' ? '深色' : '浅色'}模式`, 'theme', '切换主题')}${row('笔记布局', `当前为${D.ui.layout === 'grid' ? '网格' : '列表'}视图`, 'layout', '切换布局')}`,
      editor: `<h3>编辑体验</h3>${row('快捷键', 'Ctrl + N 新建笔记，Ctrl + K 搜索，Ctrl + S 保存。')}${row('Markdown 输入', '在行首输入 #、- 或 1. 后按空格，可创建标题或列表。')}`,
      data: `<h3>数据管理</h3>${row('导入 Markdown', '从本地 Markdown 或文本文件创建笔记。', 'import', '选择文件')}${row('批量导出', '将笔记、附件和元数据保存为 ZIP。', 'export', '导出')}${row('备份与恢复', '管理数据库备份和恢复入口。', 'backup', '打开')}`,
      attachments: `<h3>附件维护</h3>${row('维护工具', '查看附件维护状态。恢复和清理操作保留原有确认流程。', 'maintenance', '打开工具')}`,
      about: `<h3>关于 Hephaestus</h3>${row('个人知识工作台', '本地优先的 Windows 与 Web 笔记工作空间。')}`,
    };
    panel.innerHTML = sections[group];
  };
  body.addEventListener('click', e => {
    const g = e.target.closest('[data-group]');
    if (g) { group = g.dataset.group; draw(); return; }
    const a = e.target.closest('[data-action]'); if (!a) return;
    const action = a.dataset.action;
    if (action === 'theme') { $('#themeBtn').click(); draw(); return; }
    if (action === 'layout') { $(`#layoutSeg [data-layout="${D.ui.layout === 'grid' ? 'list' : 'grid'}"]`).click(); draw(); return; }
    dialog.close();
    if (action === 'import') $('#mdInput').click();
    else if (action === 'export') openBatchExport();
    else if (action === 'backup') openBackupManager();
    else if (action === 'maintenance') openAttachmentMaintenance();
  });
  draw();
}
$('#settingsEntry').onclick = () => { closeDrawer(); openWorkspaceSettings(); };
$('#maintenanceEntry').onclick = () => { closeDrawer(); openAttachmentMaintenance(); };

document.addEventListener('keydown', e => {
  const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
  if ((mod || e.altKey) && k === 'n') { e.preventDefault(); createNote(); }
  else if (mod && k === 'k') { e.preventDefault(); el.main.classList.remove('editing'); el.search.focus(); el.search.select(); }
  else if (mod && k === 's') { e.preventDefault(); if (state.sel) flush(true); }
  else if (mod && (k === 'b' || k === 'i') && el.content.contains(document.activeElement)) { e.preventDefault(); Editor.exec(k === 'b' ? 'bold' : 'italic'); }
  else if (k === 'escape') {
    if (UI.escape()) return;
    if (document.activeElement === el.search || state.q) { el.search.value = ''; state.q = ''; el.search.blur(); renderList(); }
    else if (el.app.classList.contains('fs')) Editor.toggleFs();
    else closeDrawer();
  }
});
window.addEventListener('beforeunload', () => { if (dirty) Store.save(); });
window.addEventListener('pagehide', () => { if (dirty) Store.save(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) flush(); });

/* ===================== Release download ===================== */
const applyRelease = async () => {
  const link = $('#downloadLink'), meta = $('#dlMeta');
  if (!link) return;
  try {
    const response = await fetch('/api/release');
    if (!response.ok) throw new Error('release metadata unavailable');
    const info = await response.json();
    link.href = info.download_url;
    link.title = `下载 Hephaestus Windows 版 V${info.version}`;
    link.setAttribute('aria-label', `下载 Hephaestus Windows 版 V${info.version}`);
    if (meta) meta.textContent = `V${info.version} · ${(info.size_bytes / 1048576).toFixed(1)} MB`;
  } catch (error) {
    console.warn('Hephaestus release metadata unavailable:', error);
  }
};

/* ===================== Boot ===================== */
if (new URLSearchParams(location.search).has('desktop')) document.documentElement.dataset.desktop = '1';
Icons.hydrate(); applyTheme(); applyRelease();
state.sel = null;
Store.setConflictHandler((note, server, error) => new Promise(resolve => {
  let done = false;
  const finish = choice => { if (done) return false; done = true; resolve(choice); return true; };
  const revision = server && server.revision ? server.revision : '未知';
  UI.modal({
    title: '检测到编辑冲突',
    body: `<p>服务器上的这篇笔记已有更新（服务器 revision ${esc(String(revision))}），你的修改仍保存在当前页面。</p><p>请选择保留你的内容，或重新加载服务器版本。</p>`,
    onClose: () => { if (!done) { done = true; resolve('later'); } },
    actions: [
      { label: '保留我的修改', kind: 'primary', onClick: () => finish('mine') },
      { label: '重新加载服务器', onClick: () => finish('server') },
      { label: '稍后处理', onClick: () => finish('later') },
    ],
  });
}));
Store.subscribe(s => {
  setStatus(s.label);
  if (s.mode && el.storage) renderStorage();
});
Store.init().catch(error => {
  console.error('Hephaestus DataPort 初始化失败', error);
  setStatus('本地数据已就绪，服务暂不可用');
}).finally(() => { renderAll(); });
})();
