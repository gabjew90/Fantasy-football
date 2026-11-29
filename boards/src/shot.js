// node shot.js <file.html> <outprefix>  -> <outprefix>_desk.png (1280 light) and _phone.png (400 dark); prints JS errors + overflow
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const exe = ['/opt/pw-browsers/chromium_headless_shell-1194/chrome-linux/headless_shell', '/opt/pw-browsers/chromium'].find(p => fs.existsSync(p));
  const b = await chromium.launch({ executablePath: exe, args: ['--no-sandbox'] });
  for (const [name, w, scheme] of [['desk', 1280, 'light'], ['phone', 400, 'dark']]) {
    const p = await b.newPage({ viewport: { width: w, height: 900 }, colorScheme: scheme });
    const errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.goto('file://' + require('path').resolve(process.argv[2])); await p.waitForTimeout(800);
    await p.screenshot({ path: `${process.argv[3]}_${name}.png`, fullPage: true });
    const ov = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    console.log(process.argv[2], name, 'pageerrors', errs, 'h-overflow', ov);
  }
  await b.close();
})();
