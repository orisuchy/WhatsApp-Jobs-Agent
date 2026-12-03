// Downloads the pinned llmfit release (same version as python_service/Dockerfile) into build/llmfit.
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const VERSION = '1.1.22';
const arch = { arm64: 'aarch64', x64: 'x86_64' }[process.arch];
const [triple, ext, exe] = process.platform === 'darwin' ? ['apple-darwin', 'tar.gz', 'llmfit']
  : process.platform === 'win32' ? ['pc-windows-msvc', 'zip', 'llmfit.exe'] : [];
if (!arch || !triple) { console.error(`no llmfit asset for ${process.platform}/${process.arch}`); process.exit(1); }

const name = `llmfit-v${VERSION}-${arch}-${triple}`;
const url = `https://github.com/AlexsJones/llmfit/releases/download/v${VERSION}/${name}.${ext}`;
const get = async (u) => { const r = await fetch(u); if (!r.ok) throw new Error(`${u}: ${r.status}`); return Buffer.from(await r.arrayBuffer()); };

(async () => {
  const out = path.join(__dirname, '..', 'build', 'llmfit');
  fs.rmSync(out, { recursive: true, force: true });
  fs.mkdirSync(out, { recursive: true });
  const archive = await get(url);
  const want = (await get(`${url}.sha256`)).toString().split(/\s/)[0];
  if (crypto.createHash('sha256').update(archive).digest('hex') !== want) throw new Error('llmfit checksum mismatch');
  const file = path.join(out, `${name}.${ext}`);
  fs.writeFileSync(file, archive);
  // bsdtar reads both formats; on Windows name it explicitly, Git Bash's GNU tar comes first on PATH and can't read zip
  const tar = process.platform === 'win32' ? path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'tar.exe') : 'tar';
  execFileSync(tar, ['-xf', file, '-C', out]);
  const bin = fs.readdirSync(out, { recursive: true }).find((f) => path.basename(f) === exe);
  if (!bin) throw new Error('llmfit binary not found in archive');
  fs.renameSync(path.join(out, bin), path.join(out, exe));
  fs.chmodSync(path.join(out, exe), 0o755);
  fs.rmSync(file);
  for (const e of fs.readdirSync(out)) if (e !== exe) fs.rmSync(path.join(out, e), { recursive: true, force: true });
  console.log(exe);
})().catch((e) => { console.error(e); process.exit(1); });
