// Serve this folder and screenshot index.html views with headless Chromium.
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const root = __dirname;
const types = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.wrl': 'model/vrml' };
const srv = http.createServer((req, res) => {
  const p = path.join(root, decodeURIComponent(req.url.split('?')[0]));
  fs.readFile(p, (err, data) => {
    if (err) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': types[path.extname(p)] || 'application/octet-stream' }); res.end(data);
  });
}).listen(8765, async () => {
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  for (const spec of process.argv.slice(2)) {
    const [view, out] = spec.split('=');
    const page = await browser.newPage({ viewport: { width: 1600, height: 1100 } });
    page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') console.log('[page]', m.text().slice(0, 200)); });
    page.on('pageerror', (e) => console.log('[pageerror]', e.message));
    await page.goto(`http://localhost:8765/index.html?view=${view}`);
    await page.waitForFunction(() => window.__done === true, null, { timeout: 300000 });
    await page.locator('canvas').screenshot({ path: out });
    console.log('wrote', out);
    await page.close();
  }
  await browser.close(); srv.close();
});
