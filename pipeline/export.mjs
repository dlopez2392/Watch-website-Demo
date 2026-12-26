// node pipeline/export.mjs [filter]   writes pipeline/data and pipeline/tex from the site's own code
import { createRequire } from 'node:module';
import { mkdirSync, writeFileSync } from 'node:fs';
import { createServer } from 'vite';
const { chromium } = createRequire(import.meta.url)('playwright');
const filter = process.argv[2] ?? '';
const server = await createServer({ server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
await server.listen();
const browser = await chromium.launch();
const page = await browser.newPage();
page.on('pageerror', (e) => console.error(e.stack));
await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/pipeline/export/index.html`);
await page.waitForFunction(() => window.jobs, null, { timeout: 60000 });
for (const d of ['data', 'tex']) mkdirSync(`pipeline/${d}`, { recursive: true });
for (const name of (await page.evaluate(() => window.jobs)).filter((n) => n.includes(filter))) {
  const data = await page.evaluate((n) => window.run(n), name);
  if (!data) continue;
  writeFileSync(`pipeline/${name}`, Buffer.from(data, 'base64'));
  console.log(name);
}
await browser.close();
await server.close();
