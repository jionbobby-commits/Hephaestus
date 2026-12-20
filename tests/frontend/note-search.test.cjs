const test = require('node:test');
const assert = require('node:assert/strict');
const search = require('../../static/note-search.js');

test('terms normalize whitespace, case and duplicates', () => {
  assert.deepEqual(search.terms('  Alpha  测试 alpha '), ['alpha', '测试']);
  assert.deepEqual(search.terms('  '), []);
});

test('all terms may match across title, body and tags', () => {
  const terms = search.terms('project 预算 会议');
  assert.equal(search.matches(terms, 'Project', '会议记录', ['预算']), true);
  assert.equal(search.matches(terms, 'Project', '会议记录', []), false);
});

test('excerpts include a late match and retain ordinary previews', () => {
  const body = '前言'.repeat(60) + '目标内容' + '结尾'.repeat(50);
  assert.match(search.excerpt(body, ['目标']), /目标内容/);
  assert.equal(search.excerpt('短笔记', []), '短笔记');
  assert.equal(search.excerpt('abcdef', ['missing'], 3), 'abc');
});
