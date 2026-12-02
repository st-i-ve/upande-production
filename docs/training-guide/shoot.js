// Screenshots of the four apps' web pages on the Mutara demo site (read-only: GET pages only after login).
// Usage: SITE_PASS=... node shoot.js [name=url ...]
const { chromium } = require('/mnt/data/npm-cache/_npx/9833c18b2d85bc59/node_modules/playwright');
const BASE = 'https://mutara.132.145.18.63.nip.io';
const EXE = '/home/ubuntu/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux-arm64/chrome-headless-shell';
const OUT = __dirname + '/shots/';
(async () => {
  const browser = await chromium.launch({ executablePath: EXE });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 });
  const page = await ctx.newPage();
  await page.goto(BASE + '/login');
  const r = await page.evaluate(async (pw) => {
    const res = await fetch('/api/method/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usr: 'Administrator', pwd: pw }) });
    return res.status;
  }, process.env.SITE_PASS);
  console.log('login', r);
  for (const arg of process.argv.slice(2)) {
    const [name, url, wait] = arg.split('=');
    try {
      await page.goto(BASE + url, { waitUntil: 'networkidle', timeout: 60000 });
    } catch (e) { console.log('timeout', name); }
    await page.waitForTimeout(+(wait || 3500));
    await page.screenshot({ path: OUT + name + '.png' });
    console.log('shot', name, page.url());
  }
  await browser.close();
})();
