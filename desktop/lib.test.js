const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const lib = require('./lib');

test('appPaths', () => {
  assert.deepStrictEqual(lib.appPaths('/u'), {
    dataDir: path.join('/u', 'data'), authDir: path.join('/u', 'whatsapp'), logDir: path.join('/u', 'logs'),
  });
});

test('backendEnv adds defaults and keeps existing OLLAMA_URL', () => {
  const e = lib.backendEnv({ A: '1' }, { port: 9, dataDir: '/d' });
  assert.deepStrictEqual(
    [e.A, e.DATA_DIR, e.PORT, e.OLLAMA_URL, e.LLMFIT_URL],
    ['1', '/d', '9', 'http://127.0.0.1:11434', 'http://127.0.0.1:8787']);
  assert.strictEqual(lib.backendEnv({ OLLAMA_URL: 'http://x' }, { port: 9, dataDir: '/d' }).OLLAMA_URL, 'http://x');
});

test('agentEnv', () => {
  const e = lib.agentEnv({}, { port: 9, authDir: '/a', chromePath: '/c' });
  assert.strictEqual(e.ELECTRON_RUN_AS_NODE, '1');
  assert.strictEqual(e.ANALYZE_URL, 'http://127.0.0.1:9/analyze');
  assert.strictEqual(e.WWEBJS_AUTH_DIR, '/a');
  assert.strictEqual(e.CHROME_PATH, '/c');
});

test('backoff doubles and caps at 60s', () => {
  assert.deepStrictEqual([0, 1, 2, 5, 6, 20].map(lib.backoff), [1000, 2000, 4000, 32000, 60000, 60000]);
});

test('nextFailures resets only after 5 minutes', () => {
  assert.strictEqual(lib.nextFailures(3, 299_999), 4);
  assert.strictEqual(lib.nextFailures(3, 300_000), 1);
});

test('removeSingletonLocks recursive; missing dir ok', () => {
  assert.doesNotThrow(() => lib.removeSingletonLocks('/definitely/not/here'));
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'sl-'));
  fs.mkdirSync(path.join(d, 'a', 'b'), { recursive: true });
  fs.writeFileSync(path.join(d, 'a', 'b', 'SingletonLock'), '');
  fs.writeFileSync(path.join(d, 'SingletonLock'), '');
  fs.writeFileSync(path.join(d, 'keep'), '');
  lib.removeSingletonLocks(d);
  assert.ok(!fs.existsSync(path.join(d, 'SingletonLock')));
  assert.ok(!fs.existsSync(path.join(d, 'a', 'b', 'SingletonLock')));
  assert.ok(fs.existsSync(path.join(d, 'keep')));
});

test('startupFailurePage is a data URL naming the log folder', () => {
  const u = lib.startupFailurePage('/my <logs>');
  assert.ok(u.startsWith('data:text/html'));
  const html = decodeURIComponent(u.split(',')[1]);
  assert.ok(html.includes('/my &lt;logs&gt;'));
});
