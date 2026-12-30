'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { resolveTheme, nextTheme } = require(path.join(__dirname, '..', '..', 'static', 'theme.js'));

test('system theme resolves to the current OS appearance', () => {
  assert.equal(resolveTheme('system', true), 'dark');
  assert.equal(resolveTheme('system', false), 'light');
  assert.equal(resolveTheme('dark', false), 'dark');
  assert.equal(resolveTheme('light', true), 'light');
});
test('first theme button click visibly switches from the system-derived appearance', () => {
  for (const prefersDark of [true, false]) {
    const initial = resolveTheme('system', prefersDark);
    const first = nextTheme('system', prefersDark);
    assert.notEqual(first, initial);
    const second = nextTheme(first, prefersDark);
    assert.notEqual(second, first);
    assert.equal(second, initial);
  }
});
test('page loads the theme helper before script.js and uses it for button and settings', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'index.html'), 'utf8');
  const helper = html.indexOf('/static/theme.js');
  const main = html.indexOf('/static/script.js');
  assert.ok(helper > 0 && helper < main);
  const source = fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'script.js'), 'utf8');
  assert.ok(source.includes('HephaestusTheme.resolveTheme'));
  assert.ok(source.includes('HephaestusTheme.nextTheme'));
});
