'use strict';
/* Resolve the persisted tri-state theme without changing the backend contract. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.HephaestusTheme = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  function resolveTheme(theme, prefersDark) {
    if (theme === 'dark' || theme === 'light') return theme;
    return prefersDark ? 'dark' : 'light';
  }
  function nextTheme(theme, prefersDark) {
    return resolveTheme(theme, prefersDark) === 'dark' ? 'light' : 'dark';
  }
  return Object.freeze({ resolveTheme, nextTheme });
});
