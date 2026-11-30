import { chromium } from 'playwright';

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
const pages = browser.contexts().flatMap((c) => c.pages());
const page = pages.find((p) => p.url().includes('admin.gymowl.in'));
if (!page) {
  console.error('No GymOWl page on CDP 9222');
  process.exit(1);
}
console.log('before', page.url());
await page.goto('https://admin.gymowl.in/dashboard', {
  waitUntil: 'domcontentloaded',
  timeout: 60000,
});
await page.waitForTimeout(2500);
console.log('after', page.url());
await browser.close();
