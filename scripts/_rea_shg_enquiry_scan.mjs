import { chromium } from 'playwright';

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
const page = browser
  .contexts()
  .flatMap((c) => c.pages())
  .find((p) => p.url().includes('/crm/leads'));
if (!page) {
  console.error('No SHG leads page');
  process.exit(1);
}

const lines = (await page.locator('body').innerText())
  .split(/\n+/)
  .map((s) => s.trim())
  .filter(Boolean);
console.log(
  'LINES',
  JSON.stringify(
    lines
      .filter((l) =>
        /Lead|Enquir|Open|Closed|Pipeline|Add|Quick|Export|Follow|Status|Source|Search|Filter|Convert|Sale|All|Date|Priority|Score/i.test(
          l,
        ),
      )
      .slice(0, 80),
  ),
);

// Row action links/buttons sample
const rowActions = await page.locator('table a, table button, .dropdown-menu a, .btn').evaluateAll((els) =>
  [...new Set(els.map((e) => (e.textContent || '').trim()).filter((t) => t && t.length < 60))].slice(0, 60),
);
console.log('ACTIONS', JSON.stringify(rowActions));

await browser.close();
