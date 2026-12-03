// Usage: node check-bundle.js <dir> — exit 1 if personal files ended up in the build output.
const fs = require('node:fs');
const path = require('node:path');

const FORBIDDEN_DIRS = new Set(['data', 'files', '.wwebjs_auth', '.scratch']);
// ponytail: any "*key*.json" counts, including legit package files (e.g. monkey.json); allow-list one if it ever bites
const forbidden = (name, isDir) => (isDir ? FORBIDDEN_DIRS.has(name) : name === '.env' || /key.*\.json$/i.test(name));

function walk(dir, hits) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (forbidden(e.name, e.isDirectory())) hits.push(p);
    else if (e.isDirectory()) walk(p, hits);
  }
  return hits;
}

const root = process.argv[2];
if (!root) { console.error('usage: check-bundle.js <dir>'); process.exit(2); }
const hits = walk(root, []);
hits.forEach((h) => console.error(`forbidden: ${h}`));
process.exit(hits.length ? 1 : 0);
