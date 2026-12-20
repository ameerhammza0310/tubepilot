const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 794, height: 1123 }, deviceScaleFactor: 1.5 });
  await p.goto('file://' + process.argv[2], { waitUntil: 'networkidle' });
  await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(800);
  const fams = await p.evaluate(() => [...document.fonts].filter((f) => f.status === 'loaded').map((f) => f.family + ' ' + f.weight));
  console.log('fonts', [...new Set(fams)].join(', '));
  // overflow check: elements extending past the page's content bottom (above the footer)
  const over = await p.evaluate(() => [...document.querySelectorAll('.page')].map((pg, i) => {
    const r = pg.getBoundingClientRect(); const foot = pg.querySelector('.foot');
    const limit = foot ? foot.getBoundingClientRect().top - 8 : r.bottom;
    let max = 0; pg.querySelectorAll(':scope > *:not(.foot):not(.cv-art)').forEach((e) => { max = Math.max(max, e.getBoundingClientRect().bottom); });
    return { page: i + 1, spare: Math.round(limit - max) };
  }));
  console.log(over.map((o) => `${o.page}:${o.spare}`).join(' '));
  if (process.argv[3]) await p.pdf({ path: process.argv[3], format: 'A4', printBackground: true, preferCSSPageSize: true });
  if (process.argv[4]) { await p.emulateMedia({ media: 'print' }); const pages = await p.$$('.page');
    for (let i = 0; i < pages.length; i++) await pages[i].screenshot({ path: `${process.argv[4]}/pg${String(i + 1).padStart(2, '0')}.png` }); }
  await b.close();
})();
