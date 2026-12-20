/* Local note search helpers, shared with the Node test runner. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.NoteSearch = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const terms = query => [...new Set(String(query || '').trim().toLowerCase().split(/\s+/).filter(Boolean))];
  const matches = (queryTerms, title, body, tags) => {
    const text = [title, body, ...(tags || [])].join(' ').toLowerCase();
    return queryTerms.every(term => text.includes(term));
  };
  const excerpt = (body, queryTerms, limit = 80) => {
    const text = String(body || '');
    if (!queryTerms.length || text.length <= limit) return text.slice(0, limit);
    const lower = text.toLowerCase();
    const hits = queryTerms.map(term => lower.indexOf(term)).filter(index => index >= 0);
    if (!hits.length) return text.slice(0, limit);
    const start = Math.max(0, Math.min(...hits) - Math.floor(limit / 4));
    const end = Math.min(text.length, start + limit);
    return (start ? '…' : '') + text.slice(start, end) + (end < text.length ? '…' : '');
  };
  return { terms, matches, excerpt };
});
