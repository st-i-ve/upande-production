// Interactive screenshots: open a block drawer, a protocol, etc. Read-only (clicks open panels; nothing is saved).
const { chromium } = require('/mnt/data/npm-cache/_npx/9833c18b2d85bc59/node_modules/playwright');
const BASE = 'https://mutara.132.145.18.63.nip.io';
const EXE = '/home/ubuntu/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux-arm64/chrome-headless-shell';
const OUT = __dirname + '/shots/';
const steps = require(process.argv[2]);
(async () => {
  const browser = await chromium.launch({ executablePath: EXE });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 });
  const page = await ctx.newPage();
  await page.goto(BASE + '/login');
  await page.evaluate(async (pw) => fetch('/api/method/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usr: 'Administrator', pwd: pw }) }), process.env.SITE_PASS);
  // Personal data: collect every Employee / User full name (read-only GET) and mask them in the page before each shot.
  const names = await page.evaluate(async () => {
    const get = async (dt, f) => { const r = await fetch(`/api/resource/${dt}?fields=["${f}"]&limit_page_length=0`); const j = await r.json(); return (j.data || []).map(x => x[f]); };
    const all = [...await get('Employee', 'employee_name'), ...await get('Employee', 'first_name'), ...await get('User', 'full_name'), ...await get('User', 'first_name')];
    return [...new Set(all.filter(n => n && n.length > 2 && !/^(Administrator|Guest|Upande|Mutara|Production|Admin|Manager|Supervisor|HR|Accounts)$/i.test(n)))].sort((a, b) => b.length - a.length);
  });
  console.log('masking', names.length, 'names');
  const mask = async () => page.evaluate((names) => {
    const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re = new RegExp('\\b(' + names.map(esc).join('|') + ')\\b', 'gi');
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n; while ((n = w.nextNode())) { if (re.test(n.nodeValue)) { re.lastIndex = 0; n.nodeValue = n.nodeValue.replace(re, '••••'); } re.lastIndex = 0; }
    document.querySelectorAll('input').forEach(i => { if (re.test(i.value)) { i.value = i.value.replace(re, '••••'); } re.lastIndex = 0; });
  }, names);
  for (const s of steps) {
    try {
      if (s.url) { await page.goto(BASE + s.url, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => {}); await page.waitForTimeout(s.wait || 3500); }
      for (const c of (s.click || [])) { await page.locator(c).first().click({ timeout: 8000 }); await page.waitForTimeout(2500); }
      if (s.scroll) { await page.mouse.wheel(0, s.scroll); await page.waitForTimeout(1200); }
      if (s.text) { console.log('TEXT', s.name, (await page.innerText('body')).slice(0, s.text)); }
      if (s.name) { await mask(); await page.screenshot({ path: OUT + s.name + '.png', fullPage: !!s.full }); console.log('shot', s.name); }
    } catch (e) { console.log('ERR', s.name, e.message.split('\n')[0]); }
  }
  await browser.close();
})();
