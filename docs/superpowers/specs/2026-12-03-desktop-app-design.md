# Desktop app (Mac + Windows) — design

## Intent
Job-seekers who have never used a terminal download Job Agent, double-click it, scan the WhatsApp QR code, and get matched jobs. No Docker, no `.env`, no command line.

## Goals
- One download per platform: `.dmg` for Mac (Apple chip, Intel), installer `.exe` for Windows.
- Opens a window with the existing web page. All setup happens there.
- Survives what Docker handled before: restarts after the watchdog, clean quit, data kept between runs.
- Docker setup keeps working unchanged; all 144 Python + 29 Node tests stay green.

## Non-goals
- Code signing / notarization (decided: not for now). README explains how to open an unsigned app.
- Auto-update, Linux app, start-at-login, bundling Ollama, Android (see below).

## Anti-goals
- Any personal data (`.env`, `data/`, `python_service/files/`, key files, WhatsApp session) inside a built app.
- Two agents linked to the same WhatsApp account during testing (every job forwarded twice).
- The UI reachable from the network (it has no login and accepts key uploads).

## Approaches
- **A. Electron, everything bundled (picked).** Electron's built-in Node runs the WhatsApp side; the Python backend is frozen with PyInstaller; a Chrome for Testing build ships inside. ~300 MB. Builds on GitHub Actions.
- B. Launcher over Docker. Dropped: users must install Docker Desktop, the exact barrier we remove.
- C. Tauri + sidecars. Dropped: same three runtimes to wire per OS, saves ~100 MB only.

## Design

### Layout
New `desktop/` folder: `package.json` (electron, electron-builder), `main.js`, `backend.spec` (PyInstaller), `scripts/` for fetching Chrome. Nothing else moves.

### Electron main process (`desktop/main.js`)
- Single-instance lock; a second launch focuses the existing window.
- Paths under the per-user app-data folder (`app.getPath('userData')`): `data/` (= `DATA_DIR`), `whatsapp/` (WhatsApp session), `logs/backend.log`, `logs/whatsapp.log`.
- Picks a free port on `127.0.0.1`.
- Starts the backend binary with env `DATA_DIR`, `PORT`, `OLLAMA_URL=http://127.0.0.1:11434`, `LLMFIT_URL=http://127.0.0.1:8787`; waits for `/api/status`, then opens the window on `http://127.0.0.1:<port>`.
- Starts the WhatsApp side with `child_process.fork(whatsapp-agent.js)` under `ELECTRON_RUN_AS_NODE=1`, env `ANALYZE_URL`, `CHROME_PATH`, `WWEBJS_AUTH_DIR`. Deletes stale `SingletonLock` files first (what the Docker CMD does).
- Restarts either child when it exits (replaces `restart: unless-stopped`), with a short back-off so a crash loop doesn't spin.
- On quit: kills both children. Closing the window quits the app (no tray for now).
- Startup error (backend never answers) → a plain error page with the log folder path.

### Code changes in the existing services (env-driven, Docker defaults unchanged)
- `whatsapp-agent.js`: `executablePath` from `CHROME_PATH` (default `/usr/bin/chromium`); `LocalAuth({ dataPath: WWEBJS_AUTH_DIR })` when set.
- Python: an entry script that runs `uvicorn.run(main.app, host="127.0.0.1", port=PORT)` (frozen apps can't use the `"main:app"` string). Static files located relative to the frozen bundle.
- First run with Ollama not reachable and no cloud key: the existing AI setup area shows a "Download Ollama" link (ollama.com/download) beside the cloud-key option.

### Packaging
- PyInstaller `--onedir` from an explicit list of modules plus `static/`. No globbing of the service folder.
- Chrome: `@puppeteer/browsers` downloads Chrome for Testing (version matching the pinned puppeteer) per platform at build time, shipped as `extraResources`.
- llmfit: shipped if the pinned release has a macOS/Windows build, else Manual hardware mode shows its existing "could not reach llmfit" hint.
- electron-builder `files` is an allow-list. CI lists the built app's contents and fails if `.env`, `data`, `files/`, `*.json` keys, or `.wwebjs_auth` appear.
- Mac unsigned: ad-hoc signature (`codesign -s -`) so Apple-chip Macs say "unidentified developer" (fixable with right-click → Open / Open Anyway) instead of "damaged".

### Release
- `.github/workflows/release.yml` on a `v*` tag: matrix macos-14 (arm64), macos-13 (x64), windows-latest. Each builds backend + Chrome + app, uploads to a **draft** GitHub Release.
- README: a "Download" section first (link to Releases, the unsigned-app steps for Mac and Windows SmartScreen "More info → Run anyway", Ollama or cloud key). Docker instructions stay as the developer path.

### Testing
- Existing test suites unchanged and green.
- Local Mac build launched with a temp user-data folder: reaches the QR screen, Check AI answers, quit leaves no processes. Not linked to the real WhatsApp account while Docker is live.
- Windows: only through CI after the user allows a push + tag.

## Left to the builder
Exact back-off numbers, port-picking method, Chrome version pinning mechanics, PyInstaller hidden imports, window size/icon (reuse `static/logo.png`).

## Android (answer to the side question)
Not with this design: whatsapp-web.js needs a desktop Chrome it can drive, which Android doesn't offer. Possible paths, both separate projects:
- A native app that reads WhatsApp **notifications** (NotificationListenerService), sends the text to an AI (cloud key; local models on phones are weak), and posts matches as its own notifications. Feasible, but: muted groups — most job groups — don't produce notifications, long messages can be cut, and Android kills background work.
- Run the agent on a computer and make the web page phone-friendly — the phone just views it.
