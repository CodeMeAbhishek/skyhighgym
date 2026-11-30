import { chromium } from 'playwright';

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
const pages = browser.contexts().flatMap((c) => c.pages());
const page = pages.find((p) => p.url().includes('enquiry/list'));
if (!page) {
  console.error('No enquiry page');
  process.exit(1);
}

// Ensure add modal closed
await page.keyboard.press('Escape');
await page.waitForTimeout(400);

const before = await page.evaluate(() => document.body.innerText.length);
const more = page.locator('button').filter({ hasText: 'more_vert' }).first();
await more.scrollIntoViewIfNeeded();
await more.click({ force: true });
await page.waitForTimeout(1200);
const afterHtml = await page.evaluate(() => {
  const candidates = [...document.querySelectorAll('div,ul,li,button,a,span')].filter((el) => {
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none') return false;
    const r = el.getBoundingClientRect();
    if (r.width < 40 || r.height < 20) return false;
    // floating menus tend to have high z-index
    const z = Number(st.zIndex) || 0;
    return z >= 1000 || (el.getAttribute('role') === 'menu') || (el.className || '').toString().match(/menu|popover|dropdown|MuiMenu/i);
  });
  return candidates.slice(0, 20).map((el) => ({
    tag: el.tagName,
    role: el.getAttribute('role'),
    cls: (el.className || '').toString().slice(0, 120),
    text: (el.innerText || '').trim().slice(0, 400),
    z: getComputedStyle(el).zIndex,
  }));
});
console.log('FLOATERS', JSON.stringify(afterHtml, null, 2));
console.log('delta_text', (await page.evaluate(() => document.body.innerText.length)) - before);

await page.keyboard.press('Escape');
await browser.close();
