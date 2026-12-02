// Build the training guide PDF: node build.js [out.pdf]
// 1. renders guide.html (diagrams drawn in-page), 2. finds each §marker§ page with pdftotext and writes the TOC
// page numbers, 3. renders again, 4. renders cover.html, 5. joins cover + body with pdfunite.
// Screenshots: shots/*.png are converted to shots/*.jpg first (python3 + PIL), see build.sh.
const { chromium } = require('/mnt/data/npm-cache/_npx/9833c18b2d85bc59/node_modules/playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const EXE = '/home/ubuntu/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux-arm64/chrome-headless-shell';
const DIR = __dirname;
const OUT = process.argv[2] || path.join(DIR, 'Upande_Apps_Training_Guide.pdf');
const TMP = path.join(DIR, 'build');
fs.mkdirSync(TMP, { recursive: true });

const leaf = `<svg width="9" height="9" viewBox="0 0 24 24" style="vertical-align:-1px"><path d="M4 20C4 10 10 4 20 4c0 10-6 16-16 16z" fill="#5f9e4f"/></svg>`;
const header = `<div style="font-family:Poppins,sans-serif;font-size:7px;color:#7a887b;width:100%;padding:0 16mm;display:flex;justify-content:space-between;letter-spacing:0.12em;text-transform:uppercase">
  <span>${leaf}&nbsp; Upande apps training guide</span><span>Production · SCP · CNP · Work Management</span></div>`;
const footer = `<div style="font-family:Poppins,sans-serif;font-size:7.5px;color:#4a5a4c;width:100%;padding:0 16mm;display:flex;justify-content:space-between">
  <span>2 December 2026 · internal, no personal data</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>`;

async function render(page, file) {
  await page.pdf({ path: file, format: 'A4', printBackground: true, displayHeaderFooter: true, headerTemplate: header, footerTemplate: footer,
    margin: { top: '20mm', bottom: '18mm', left: '16mm', right: '16mm' } });
}
function markers(pdf) {
  const pages = execFileSync('pdfinfo', [pdf]).toString().match(/Pages:\s+(\d+)/)[1] * 1;
  const found = {};
  for (let p = 1; p <= pages; p++) {
    const t = execFileSync('pdftotext', ['-f', p, '-l', p, pdf, '-']).toString();
    for (const m of t.matchAll(/§(S[\d_]+)§/g)) if (!found[m[1]]) found[m[1]] = p;
  }
  return { pages, found };
}

(async () => {
  const browser = await chromium.launch({ executablePath: EXE });
  const page = await browser.newPage();
  await page.goto('file://' + path.join(DIR, 'guide.html'), { waitUntil: 'networkidle' });
  await page.waitForSelector('body[data-ready="1"]');
  await page.evaluate(() => document.fonts.ready);
  const pass1 = path.join(TMP, 'body1.pdf');
  await render(page, pass1);
  const m1 = markers(pass1);
  await page.evaluate(found => document.querySelectorAll('[data-pg]').forEach(e => { e.textContent = found[e.dataset.pg] || '?'; }), m1.found);
  const body = path.join(TMP, 'body.pdf');
  await render(page, body);
  const m2 = markers(body);
  const drift = Object.keys(m2.found).filter(k => m2.found[k] !== m1.found[k]);
  console.log('body pages', m2.pages, 'markers', Object.keys(m2.found).length, drift.length ? 'DRIFT ' + drift : 'stable');
  const missing = await page.evaluate(() => [...document.querySelectorAll('[data-pg]')].filter(e => e.textContent === '?').map(e => e.dataset.pg));
  if (missing.length) console.log('missing markers', missing);

  const cp = await browser.newPage();
  await cp.goto('file://' + path.join(DIR, 'cover.html'), { waitUntil: 'networkidle' });
  await cp.evaluate(() => document.fonts.ready);
  const cover = path.join(TMP, 'cover.pdf');
  await cp.pdf({ path: cover, format: 'A4', printBackground: true, margin: { top: 0, bottom: 0, left: 0, right: 0 }, pageRanges: '1' });
  await browser.close();
  execFileSync('pdfunite', [cover, body, OUT]);
  console.log('wrote', OUT);
})();
