const fs = require('node:fs');
const path = require('node:path');

const appPaths = (userData) => ({
  dataDir: path.join(userData, 'data'),
  authDir: path.join(userData, 'whatsapp'),
  logDir: path.join(userData, 'logs'),
});

const backendEnv = (base, { port, dataDir }) => ({
  OLLAMA_URL: 'http://127.0.0.1:11434',
  LLMFIT_URL: 'http://127.0.0.1:8787',
  ...base,
  DATA_DIR: dataDir,
  PORT: String(port),
});

const agentEnv = (base, { port, authDir, chromePath }) => ({
  ...base,
  ELECTRON_RUN_AS_NODE: '1',
  ANALYZE_URL: `http://127.0.0.1:${port}/analyze`,
  WWEBJS_AUTH_DIR: authDir,
  CHROME_PATH: chromePath,
});

const backoff = (failures) => Math.min(1000 * 2 ** failures, 60000);

const STABLE_MS = 5 * 60 * 1000;
// Consecutive-failure count after a child that ran `ranMs`: a long run resets to 1.
const nextFailures = (failures, ranMs) => (ranMs >= STABLE_MS ? 1 : failures + 1);

function removeSingletonLocks(dir) {
  let entries;
  try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
  for (const e of entries) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) removeSingletonLocks(p);
    else if (e.name === 'SingletonLock') fs.rmSync(p, { force: true });
  }
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

const startupFailurePage = (logDir) => 'data:text/html;charset=utf-8,' + encodeURIComponent(
  `<body style="font-family:sans-serif;padding:2em"><h2>Job Agent could not start</h2>` +
  `<p>The backend did not come up. See the logs in:</p><p><code>${esc(logDir)}</code></p></body>`);

module.exports = { appPaths, backendEnv, agentEnv, backoff, nextFailures, removeSingletonLocks, startupFailurePage };
