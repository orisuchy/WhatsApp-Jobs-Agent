const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const check = (dir) => spawnSync(process.execPath, [path.join(__dirname, 'check-bundle.js'), dir]).status;
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'bundle-'));

test('clean dir passes', () => {
  const d = tmp();
  fs.mkdirSync(path.join(d, 'a'));
  fs.writeFileSync(path.join(d, 'a', 'ok.txt'), 'x');
  assert.strictEqual(check(d), 0);
});

for (const bad of ['.env', 'data/x.json', 'files/cv.pdf', 'google-key.json', '.wwebjs_auth/s', '.scratch/n.md']) {
  test(`forbidden ${bad} fails`, () => {
    const d = tmp();
    const p = path.join(d, 'deep', bad);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, 'x');
    assert.strictEqual(check(d), 1);
  });
}
