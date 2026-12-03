# Desktop App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Job Agent as an unsigned Mac `.dmg` (arm64, x64) and Windows installer `.exe` that runs without Docker.

**Architecture:** An Electron main process supervises two children: the PyInstaller-frozen FastAPI backend and `whatsapp-agent.js` (forked under `ELECTRON_RUN_AS_NODE`), driving a bundled Chrome for Testing. The window loads the existing web page from `127.0.0.1:<free port>`. All per-user state lives under Electron `userData`.

**Tech Stack:** Electron + electron-builder, PyInstaller (onedir), `@puppeteer/browsers`, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-03-desktop-app-design.md`

## Global Constraints

- Docker behaviour unchanged: every new knob is an env var whose default is today's value.
- Bind `127.0.0.1` only.
- Packaging is an allow-list; built output must never contain `.env`, `data/`, `files/`, `*key*.json`, `.wwebjs_auth`.
- No signing. Mac gets an ad-hoc signature.
- No push/tag without the user's go-ahead. Local test uses a temp userData; never link the real WhatsApp account while Docker runs.
- Commits: author Ori Suchy <orisuchy@gmail.com>, with the session trailer lines.

## Review Focus

- Backend exits/crashes at start (port taken, bad settings): app shows an error page with the log folder, not a blank window. → Task 4 test `startupFailurePage`.
- WhatsApp child crash-loops (Chrome missing): back-off grows, no CPU spin. → Task 4 test `backoff`.
- Second launch while running: focuses existing window, no second WhatsApp client. → Task 4 (single-instance lock, manual check in Task 5).
- Quit while children run: no orphan backend/Chrome processes left. → Task 5 smoke step.
- Fresh install, Ollama not installed: page says how to get it. → Task 3 test.

---

### Task 1: Node env hooks

**Files:** Modify `node_service/whatsapp-agent.js` (`clientOptions`), Test `node_service/whatsapp-agent.test.js`

- [ ] Tests: `clientOptions` uses `process.env.CHROME_PATH` as `puppeteer.executablePath` when set, else `/usr/bin/chromium`; `LocalAuth` gets `dataPath: WWEBJS_AUTH_DIR` when set (assert `opts.authStrategy.dataPath` resolves to it), default otherwise.
- [ ] Run `cd node_service && rtk proxy npm test` → new tests fail.
- [ ] Implement in `clientOptions(webVersion, env = process.env)`.
- [ ] Tests pass (29 + new). Commit.

### Task 2: Frozen-friendly backend entry

**Files:** Create `python_service/desktop_entry.py`, Test `python_service/tests/test_desktop_entry.py`

- [ ] Test: `desktop_entry.server_config({"PORT": "8123"}) == ("127.0.0.1", 8123)`; default port 8000.
- [ ] Implement `server_config(env) -> tuple[str, int]` and `if __name__ == "__main__": uvicorn.run(main.app, host, port, log_config=None)` (object import, not string).
- [ ] Python suite passes in the container (144 + new). Commit.

### Task 3: "Install Ollama" hint

**Files:** Modify `python_service/main.py` (`/api/models`), `python_service/static/index.html` (models loader), Test `python_service/tests/test_health.py`

- [ ] Test: with provider ollama and `list_models` returning an error, `/api/models` includes `"hint": "ollama_missing"`; cloud provider error → no hint.
- [ ] Implement; UI shows a warn box in the AI section: "Ollama isn't running on this computer. Download it from ollama.com/download, or choose a cloud provider and paste its API key." with a link.
- [ ] Tests pass. Commit.

### Task 4: Electron supervisor

**Files:** Create `desktop/package.json`, `desktop/main.js`, `desktop/lib.js`, Test `desktop/lib.test.js`

**Interfaces (lib.js, pure, tested):**
- `appPaths(userData) -> {dataDir, authDir, logDir}` (`data`, `whatsapp`, `logs`)
- `backendEnv(base, {port, dataDir}) -> env` adds `DATA_DIR, PORT, OLLAMA_URL=http://127.0.0.1:11434, LLMFIT_URL=http://127.0.0.1:8787`, keeps an existing `OLLAMA_URL`
- `agentEnv(base, {port, authDir, chromePath}) -> env` adds `ELECTRON_RUN_AS_NODE=1, ANALYZE_URL=http://127.0.0.1:<port>/analyze, WWEBJS_AUTH_DIR, CHROME_PATH`
- `backoff(failures) -> ms`: 1000·2^n capped at 60000; reset after a child ran 5 min.
- `removeSingletonLocks(dir)`: deletes `SingletonLock` files under dir, recursive, missing dir ok.
- `startupFailurePage(logDir) -> string` data-URL HTML naming the log folder.

main.js (not unit tested; smoke-tested in Task 5): single-instance lock; free port via `net` listen on 0; spawn backend binary from `process.resourcesPath/backend/` (dev: `python desktop_entry.py`), stdout/stderr appended to `logs/backend.log`; poll `/api/status` up to 60 s then load window else `startupFailurePage`; fork agent with `removeSingletonLocks(authDir)` first, logs to `whatsapp.log`; respawn both on exit using `backoff`; `before-quit` kills children; window-all-closed quits.

- [ ] Tests for each lib function → fail → implement → pass (`cd desktop && npm test`). Commit.

### Task 5: Packaging + local Mac build

**Files:** Create `desktop/backend.spec`, `desktop/scripts/fetch-chrome.js`, `desktop/scripts/check-bundle.js`, electron-builder config in `desktop/package.json`

- [ ] `backend.spec`: onedir, entry `python_service/desktop_entry.py`, explicit `datas` = `static/` only, hidden imports for uvicorn.
- [ ] `fetch-chrome.js`: `@puppeteer/browsers` install Chrome for Testing at the version the pinned puppeteer expects into `desktop/build/chrome`; prints the executable relative path; main.js resolves it under `resourcesPath/chrome`.
- [ ] electron-builder: `files` = `main.js, lib.js, package.json`; `extraResources` = backend dist, chrome, `node_service/{whatsapp-agent.js,logger.js,package.json,node_modules}`; mac dmg arm64/x64 with `identity: null` + afterPack ad-hoc `codesign --force --deep -s -`; win nsis.
- [ ] `check-bundle.js <dir>`: walks the output, exits 1 on any forbidden path (Global Constraints). Test it with a temp dir containing `.env` → exit 1.
- [ ] Build locally on Mac; run `check-bundle.js` on the `.app`; launch with `--user-data-dir` pointing to a temp folder (and a non-8000 port): QR screen shows, Check AI answers, second launch focuses, quit leaves no `job-agent`/Chrome processes (`pgrep`). Commit.

### Task 6: Release workflow + README

**Files:** Create `.github/workflows/release.yml`, Modify `README.md`

- [ ] Workflow on `v*` tags: matrix macos-14, macos-13, windows-latest; setup Python 3.11 + Node 20; pip install + pyinstaller; `npm ci` in node_service and desktop; fetch-chrome; electron-builder `--publish always` to a draft release; run check-bundle before publishing.
- [ ] README: "Download" section at top — Releases link, Mac "right-click → Open / Open Anyway", Windows "More info → Run anyway", get Ollama or a cloud key; Docker section relabelled as running from source. Commit.
- [ ] Ask the user before pushing a tag to test Windows.
