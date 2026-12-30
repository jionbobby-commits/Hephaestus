/* Node built-in tests for static/chat.js and the C3 DataPort AI bridge. */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const chat = require(path.join(__dirname, '..', '..', 'static', 'chat.js'));
const {
  createDataPort, createSseParser, setCapabilityResolver, setClientPlatform,
} = require(path.join(__dirname, '..', '..', 'static', 'dataport.js'));

function json(status, body) {
  return new Response(body == null ? '' : JSON.stringify(body), {
    status,
    headers: body == null ? {} : { 'Content-Type': 'application/json' },
  });
}

function v2Status() {
  return {
    data_mode: 'v2_ready', contract_version: '2.0', schema_version: 1,
    fallback: false, reason: 'test',
    legacy: { available: true, initialized: true, note_count: 0, tag_count: 0, error: null },
    v2: { schema_ready: true, migration_version: 1, note_count: 0, tag_count: 0 },
  };
}

function mockEnv(handler) {
  const calls = [];
  const fetchImpl = async (url, options = {}) => {
    const call = {
      url, method: options.method || 'GET', headers: options.headers || {},
      body: options.body ? JSON.parse(options.body) : null,
    };
    calls.push(call);
    return handler(call);
  };
  fetchImpl.calls = calls;
  return fetchImpl;
}

test('SSE parser handles chunk boundaries and malformed events', () => {
  const events = [];
  const parser = createSseParser(event => events.push(event));
  parser.push('data: {"type":"sta');
  parser.push('rt","conversation_id":"c1"}\n\ndata: {"type":"delta","text":"你');
  parser.push('好"}\n\n');
  parser.flush();
  assert.deepEqual(events.map(e => e.type), ['start', 'delta']);
  assert.equal(events[1].text, '你好');

  const broken = [];
  const bad = createSseParser(event => broken.push(event));
  bad.push('data: {not-json}\n\n');
  assert.equal(broken[0].type, 'parse_error');
});

test('markdown escapes raw HTML, blocks javascript: links and neutralizes fences', () => {
  const html = chat.renderMarkdown('**hi** <img src=x onerror=alert(1)> [x](javascript:alert(1))');
  assert.ok(html.includes('<strong>hi</strong>'));
  assert.ok(html.includes('&lt;img'));
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('javascript:'));
  assert.ok(html.includes('x'));

  const safe = chat.renderMarkdown('[官网](https://example.com/a?b=1)');
  assert.ok(safe.includes('href="https://example.com/a?b=1"'));
  assert.ok(safe.includes('rel="noopener noreferrer nofollow"'));

  const fenced = chat.renderMarkdown('\u0060\u0060\u0060html\n<script>alert(1)</script>\n\u0060\u0060\u0060');
  assert.ok(!fenced.includes('<script>'));
  assert.ok(fenced.includes('&lt;script&gt;'));
  assert.ok(fenced.includes('data-code='));
});

test('markdown blocks data, protocol-relative and encoded javascript URLs', () => {
  for (const target of [
    'javascript:alert(1)',
    'JaVaScRiPt:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'vbscript:msgbox(1)',
    '//evil.example/path',
  ]) {
    const html = chat.renderMarkdown('[链接](' + target + ')');
    assert.ok(!html.includes('href='), target);
    assert.ok(!html.includes('javascript:'), target);
    assert.ok(html.includes('链接'));
  }

  const mail = chat.renderMarkdown('[邮件](mailto:a@example.com)');
  assert.ok(mail.includes('href="mailto:a@example.com"'));

  const anchor = chat.renderMarkdown('[章节](#section-1)');
  assert.ok(anchor.includes('href="#section-1"'));
});

test('markdown escapes attribute-breaking and event-handler payloads', () => {
  const html = chat.renderMarkdown(
    '[x](https://example.com/" onmouseover="alert(1)) <svg/onload=alert(1)>',
  );
  assert.ok(!html.includes('onmouseover="alert(1)"'));
  assert.ok(!html.includes('<svg'));
  assert.ok(html.includes('&quot;'));
  assert.ok(html.includes('&lt;svg'));
});
test('chat reducer replaces optimistic messages and preserves stopped content', () => {
  let messages = [
    { id: 'local-u', role: 'user', content: '你好', clientId: 'c-1', optimistic: true },
    { id: 'local-a', role: 'assistant', content: '', status: 'pending', optimistic: true },
  ];
  let result = chat.applyChatEvent(messages, {
    type: 'start',
    user_message: { id: 'u1', role: 'user', content: '你好', client_id: 'c-1', status: 'complete' },
    assistant_message: { id: 'a1', role: 'assistant', content: '', status: 'streaming' },
  });
  assert.equal(result.messages.length, 2);
  assert.equal(result.messages[0].id, 'u1');
  assert.equal(result.messages[0].optimistic, false);
  assert.equal(result.messages[1].id, 'a1');
  assert.equal(result.streaming, true);

  result = chat.applyChatEvent(result.messages, { type: 'delta', message_id: 'a1', text: '你好' });
  assert.equal(result.messages[1].content, '你好');
  result = chat.applyChatEvent(result.messages, {
    type: 'stopped', message: { id: 'a1', role: 'assistant', content: '你好', status: 'stopped' },
  });
  assert.equal(result.stopped, true);
  assert.equal(result.finished, true);
  assert.equal(result.messages[1].content, '你好');
  assert.equal(result.messages[1].status, 'stopped');

  const failed = chat.applyChatEvent(result.messages, { type: 'error', error: 'provider_error', message: '连接失败' });
  assert.equal(failed.messages[1].status, 'error');
  assert.equal(failed.messages[1].errorCode, 'provider_error');
  assert.equal(failed.error, '连接失败');
});

test('chat reducer shows tool progress as transient message metadata', () => {
  let result = chat.applyChatEvent([], {
    type: 'start',
    user_message: { id: 'u1', role: 'user', content: '查标签', client_id: 'c1', status: 'complete' },
    assistant_message: { id: 'a1', role: 'assistant', content: '', status: 'streaming' },
  });
  result = chat.applyChatEvent(result.messages, { type: 'tool_start', message_id: 'a1', tool: 'list_tags', label: '正在查看标签' });
  assert.equal(result.messages[1].toolEvents.length, 1);
  assert.equal(result.messages[1].toolEvents[0].status, 'running');
  result = chat.applyChatEvent(result.messages, { type: 'tool_result', message_id: 'a1', tool: 'list_tags', ok: true, summary: '找到 2 个标签' });
  assert.equal(result.messages[1].toolEvents[0].status, 'done');
  assert.equal(result.messages[1].toolEvents[0].summary, '找到 2 个标签');
  result = chat.applyChatEvent(result.messages, {
    type: 'done', reply: { assistant_message: { id: 'a1', role: 'assistant', content: '最终回答', status: 'complete' } },
  });
  assert.equal(result.messages[1].content, '最终回答');
  assert.equal(result.messages[1].toolEvents[0].summary, '找到 2 个标签');
  assert.equal(result.finished, true);

  const failed = chat.applyChatEvent(result.messages, { type: 'tool_result', message_id: 'a1', tool: 'get_note', ok: false, summary: '未找到可读取的有效笔记。' });
  assert.equal(failed.messages[1].toolEvents.length, 2);
  assert.equal(failed.messages[1].toolEvents[1].status, 'failed');
});

test('persona preview shows name, style, custom prompt and fixed safety notice', () => {
  const text = chat.personaPreview({
    assistant_name: '阿尔法', assistant_style: 'academic', response_length: 'long',
    assistant_custom_prompt: '先给结论，再给证据。',
  });
  assert.ok(text.includes('阿尔法'));
  assert.ok(text.includes('学术研究'));
  assert.ok(text.includes('详细'));
  assert.ok(text.includes('先给结论，再给证据。'));
  assert.ok(text.includes('安全约束始终优先'));
});

test('DataPort AI bridge adds capability/platform headers and returns a raw SSE stream', async () => {
  setCapabilityResolver(async () => 'cap-test-token');
  setClientPlatform('desktop');
  const fetchImpl = mockEnv(call => {
    if (call.url === '/api/v2/status') return json(200, v2Status());
    if (call.url === '/api/v2/tags') return json(200, []);
    if (call.url === '/api/v2/settings' && call.method === 'GET') return json(200, { theme: 'dark', layout: 'list', sort: 'updated', locale: 'zh-CN' });
    if (call.url === '/api/v2/settings' && call.method === 'PATCH') {
      return json(200, { ...call.body, theme: 'dark', layout: 'list', sort: 'updated' });
    }
    if (call.url.includes('/api/v2/notes?')) return json(200, { items: [], total: 0 });
    if (call.url === '/api/v2/ai/conversations/c1/messages' && call.method === 'POST') {
      return new Response('data: {"type":"delta","text":"hi"}\n\n', {
        status: 200, headers: { 'Content-Type': 'text/event-stream' },
      });
    }
    throw new Error('unexpected call: ' + call.method + ' ' + call.url);
  });
  const port = createDataPort({ fetchImpl, logger: () => {}, platform: 'desktop' });
  await port.open();
  const response = await port.sendAIMessage('c1', { content: 'hello', client_message_id: 'c-1', stream: true });
  const call = fetchImpl.calls.find(item => item.url === '/api/v2/ai/conversations/c1/messages');
  assert.equal(call.headers['X-Hephaestus-Capability'], 'cap-test-token');
  assert.equal(call.headers['X-Hephaestus-Platform'], 'desktop');
  assert.ok(!call.url.includes('cap-test-token'));
  assert.deepEqual(call.body, { content: 'hello', client_message_id: 'c-1', stream: true });
  const text = await response.text();
  assert.ok(text.includes('"type":"delta"'));

  const saved = await port.updateSettings({ assistant_name: '阿尔法', assistant_style: 'academic' });
  assert.equal(saved.assistant_name, '阿尔法');
});

test('chat DOM cache registers every referenced element id including the tool grant summary', () => {
  const root = path.join(__dirname, '..', '..');
  const source = fs.readFileSync(path.join(root, 'static', 'chat.js'), 'utf8');
  const html = fs.readFileSync(path.join(root, 'static', 'index.html'), 'utf8');
  const block = source.match(/const E = \{\};[\s\S]*?\]\.forEach\(id => \{ E\[id\] = byId\(id\); \}\);/);
  assert.ok(block, 'chat element registration block should be discoverable');
  const registered = new Set([...block[0].matchAll(/'([a-zA-Z][a-zA-Z0-9]+)'/g)].map(match => match[1]));
  const referenced = new Set([...source.matchAll(/\bE\.([A-Za-z][A-Za-z0-9]*)/g)].map(match => match[1]));
  assert.deepEqual([...referenced].filter(id => !registered.has(id)), []);
  assert.ok(registered.has('chatToolSummary'));
  assert.ok(html.includes('id="chatToolSummary"'));
  assert.ok(html.includes('data-chat-tool'));
});

test('optimistic assistant ids are never sent to the stop endpoint', () => {
  assert.equal(chat.stopTargetId({ role: 'assistant', id: 'local-assistant-1', optimistic: true }), null);
  assert.equal(chat.stopTargetId({ role: 'assistant', id: 'local-assistant-1' }), null);
  assert.equal(chat.stopTargetId({ role: 'user', id: 'message-1' }), null);
  assert.equal(chat.stopTargetId({ role: 'assistant', id: 'server-message-1', optimistic: false }), 'server-message-1');
});

test('an early stop retries without an id, then stops the admitted server message', async () => {
  let targetId = null;
  const calls = [];
  const result = await chat.requestStopWhenReady({
    async stopAIGeneration(conversationId, messageId) {
      calls.push(messageId);
      if (!messageId) { targetId = 'server-message-1'; return { stopped: false }; }
      return { stopped: messageId === targetId };
    },
  }, 'conversation-1', () => targetId, () => true, { attempts: 3, delayMs: 0 });
  assert.deepEqual(calls, [undefined, 'server-message-1']);
  assert.equal(result.stopped, true);
});

test('a stop retry stops once the server message is already known', async () => {
  const calls = [];
  const result = await chat.requestStopWhenReady({
    async stopAIGeneration(conversationId, messageId) {
      calls.push([conversationId, messageId]);
      return { stopped: true };
    },
  }, 'conversation-1', () => 'server-message-1', () => true, { attempts: 3, delayMs: 0 });
  assert.deepEqual(calls, [['conversation-1', 'server-message-1']]);
  assert.equal(result.stopped, true);
});

test('a stop retry exits when the stream already finished and does not mask network errors', async () => {
  let streaming = true;
  let calls = 0;
  const finished = await chat.requestStopWhenReady({
    async stopAIGeneration() { calls += 1; streaming = false; return { stopped: false }; },
  }, 'conversation-1', () => 'server-message-1', () => streaming, { attempts: 3, delayMs: 0 });
  assert.equal(finished.stopped, false);
  assert.equal(calls, 1);
  const idle = await chat.requestStopWhenReady({
    async stopAIGeneration() { throw new Error('must not send stop for a finished stream'); },
  }, 'conversation-1', () => 'server-message-1', () => false, { attempts: 3, delayMs: 0 });
  assert.equal(idle.stopped, false);
  let failures = 0;
  await assert.rejects(() => chat.requestStopWhenReady({
    async stopAIGeneration() { failures += 1; throw new Error('network unavailable'); },
  }, 'conversation-1', () => undefined, () => true, { attempts: 3, delayMs: 0 }), /network unavailable/);
  assert.equal(failures, 1);
});

test('an unaccepted stop is bounded and returns a visible non-success result', async () => {
  let calls = 0;
  const result = await chat.requestStopWhenReady({
    async stopAIGeneration() { calls += 1; return { stopped: false }; },
  }, 'conversation-1', () => null, () => true, { attempts: 2, delayMs: 0 });
  assert.equal(result.stopped, false);
  assert.equal(calls, 2);
});
