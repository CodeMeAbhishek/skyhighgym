import { chromium } from 'playwright';

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
const pages = browser.contexts().flatMap((c) => c.pages());
const page = pages.find((p) => p.url().includes('membership-anlytics'));
if (!page) {
  console.error('No GymOWl analytics page');
  process.exit(1);
}
const inputs = await page.locator('input[placeholder="dd-mm-yyyy"]').all();
if (inputs.length >= 2) {
  await inputs[0].fill('01-01-2024');
  await inputs[1].fill('25-11-2026');
}
await page.getByRole('button', { name: 'Apply' }).click();
await page.waitForTimeout(3000);
const text = await page.locator('body').innerText();
console.log(text.slice(0, 3000));
await browser.close();
