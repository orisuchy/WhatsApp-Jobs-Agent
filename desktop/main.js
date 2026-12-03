const { app, BrowserWindow } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const lib = require('./lib');

const root = path.join(__dirname, '..');
// fetch-chrome.js records the per-OS executable path (relative) next to the download
const chromeExe = (dir) => path.join(dir, fs.readFileSync(path.join(dir, 'executable.txt'), 'utf8').trim());

function resources() {
  if (!app.isPackaged) {
    return {
      backend: ['python3', [path.join(root, 'python_service', 'desktop_entry.py')], path.join(root, 'python_service')],
      agent: path.join(root, 'node_service', 'whatsapp-agent.js'),
      chrome: process.env.CHROME_PATH || '',
    };
  }
  const r = process.resourcesPath;
  const exe = process.platform === 'win32' ? 'job-agent-backend.exe' : 'job-agent-backend';
  return {
    backend: [path.join(r, 'backend', exe), [], path.join(r, 'backend')],
    agent: path.join(r, 'node_service', 'whatsapp-agent.js'),
    chrome: process.env.CHROME_PATH || chromeExe(path.join(r, 'chrome')),
    llmfit: path.join(r, 'llmfit', process.platform === 'win32' ? 'llmfit.exe' : 'llmfit'),
  };
}

const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer().once('error', reject).listen(0, '127.0.0.1', () => {
    const { port } = s.address();
    s.close(() => resolve(port));
  });
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForBackend(port, ms = 60000) {
  for (const end = Date.now() + ms; Date.now() < end;) {
    try { if ((await fetch(`http://127.0.0.1:${port}/api/status`)).ok) return true; } catch { /* not up yet */ }
    await sleep(500);
  }
  return false;
}

let quitting = false;
const children = new Set();

// Keeps `launch()`'s child alive: respawn on exit with back-off.
function supervise(launch) {
  let failures = 0;
  const run = () => {
    if (quitting) return;
    const started = Date.now();
    const child = launch();
    children.add(child);
    child.on('exit', () => {
      children.delete(child);
      failures = lib.nextFailures(failures, Date.now() - started);
      if (!quitting) setTimeout(run, lib.backoff(failures - 1));
    });
  };
  run();
}

const logTo = (file) => fs.openSync(file, 'a');

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  let win;
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.on('before-quit', (e) => {
    if (quitting) return;
    quitting = true;
    if (!children.size) return;
    e.preventDefault();
    // SIGTERM first so Chrome shuts down; puppeteer's handler can leave the agent alive, so SIGKILL after 3 s.
    for (const c of children) c.kill();
    const force = setTimeout(() => { for (const c of children) c.kill('SIGKILL'); }, 3000);
    const poll = setInterval(() => { if (!children.size) { clearInterval(poll); clearTimeout(force); app.quit(); } }, 100);
  });
  app.on('window-all-closed', () => app.quit());
  for (const sig of ['SIGTERM', 'SIGINT']) process.on(sig, () => app.quit());

  app.whenReady().then(async () => {
    const { dataDir, authDir, logDir } = lib.appPaths(app.getPath('userData'));
    for (const d of [dataDir, authDir, logDir]) fs.mkdirSync(d, { recursive: true });
    const res = resources();
    const port = await freePort();

    win = new BrowserWindow({ width: 1200, height: 850 });

    const [cmd, args, cwd] = res.backend;
    const backendLog = logTo(path.join(logDir, 'backend.log'));
    supervise(() => spawn(cmd, args, {
      cwd, env: { ...lib.backendEnv(process.env, { port, dataDir }), ...(res.llmfit && { LLMFIT_BIN: res.llmfit }) }, stdio: ['ignore', backendLog, backendLog],
    }));

    if (!(await waitForBackend(port))) { win.loadURL(lib.startupFailurePage(logDir)); return; }
    win.loadURL(`http://127.0.0.1:${port}/`);

    const agentLog = logTo(path.join(logDir, 'whatsapp.log'));
    supervise(() => {
      lib.removeSingletonLocks(authDir);
      return spawn(process.execPath, [res.agent], {
        cwd: path.dirname(res.agent),
        env: lib.agentEnv(process.env, { port, authDir, chromePath: res.chrome }),
        stdio: ['ignore', agentLog, agentLog],
      });
    });
  });
}
