// Downloads the Chrome for Testing build the pinned puppeteer expects into build/chrome,
// and writes build/chrome/executable.txt (path relative to build/chrome) for main.js.
const fs = require('node:fs');
const path = require('node:path');
const nodeModules = path.join(__dirname, '..', '..', 'node_service', 'node_modules');
const { install, Browser, detectBrowserPlatform, computeExecutablePath } = require(path.join(nodeModules, '@puppeteer', 'browsers'));
const { PUPPETEER_REVISIONS } = require(path.join(nodeModules, 'puppeteer-core', 'lib', 'cjs', 'puppeteer', 'revisions.js'));

(async () => {
  const cacheDir = path.join(__dirname, '..', 'build', 'chrome');
  const buildId = PUPPETEER_REVISIONS.chrome;
  const platform = detectBrowserPlatform();
  await install({ browser: Browser.CHROME, buildId, cacheDir, platform });
  const exe = path.relative(cacheDir, computeExecutablePath({ browser: Browser.CHROME, buildId, cacheDir, platform }));
  fs.writeFileSync(path.join(cacheDir, 'executable.txt'), exe);
  console.log(exe);
})().catch((e) => { console.error(e); process.exit(1); });
