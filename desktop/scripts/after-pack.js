// Mac: ad-hoc sign the whole .app (no Developer ID; Gatekeeper still needs right-click → Open).
const path = require('node:path');
const { execFileSync } = require('node:child_process');

exports.default = async (ctx) => {
  if (ctx.electronPlatformName !== 'darwin') return;
  const app = path.join(ctx.appOutDir, `${ctx.packager.appInfo.productFilename}.app`);
  execFileSync('codesign', ['--force', '--deep', '-s', '-', app], { stdio: 'inherit' });
};
