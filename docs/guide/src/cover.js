// Renders cover-art.html at 3x into ../img/cover-art.jpg (run before build.py/pdf.js when the cover changes).
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 794, height: 585 }, deviceScaleFactor: 3 });
  await p.goto('file://' + path.join(__dirname, 'cover-art.html'), { waitUntil: 'networkidle' });
  await p.waitForTimeout(300);
  await p.screenshot({ path: path.join(__dirname, '..', 'img', 'cover-art.jpg'), type: 'jpeg', quality: 90 });
  await b.close();
})();
