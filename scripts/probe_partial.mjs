import { chromium } from 'playwright';

async function main() {
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const page = browser.contexts().flatMap((c) => c.pages()).find((p) => p.url().includes('admin.gymowl.in') && !p.url().includes('/login'));
  const ver = await page.evaluate(() => JSON.parse(document.querySelector('[data-page]').getAttribute('data-page')).version || '');
  const r = await page.evaluate(async ({ ver }) => {
    const res = await fetch('https://admin.gymowl.in/members/profile/document?id=831874', {
      credentials: 'include',
      headers: {
        Accept: 'text/html, application/xhtml+xml',
        'X-Inertia': 'true',
        'X-Inertia-Version': ver,
        'X-Inertia-Partial-Component': 'Members/MemberDocument',
        'X-Inertia-Partial-Data': 'member',
        'X-Requested-With': 'XMLHttpRequest',
      },
    });
    const text = await res.text();
    return { status: res.status, len: text.length, text: text.slice(0, 500) };
  }, { ver });
  console.log(r.status, r.len, r.text.slice(0, 300));
  const list = await page.evaluate(async () => {
    const res = await fetch('https://admin.gymowl.in/members/list?page=1&per_page=100', {
      credentials: 'include',
      headers: { Accept: 'text/html, application/xhtml+xml', 'X-Inertia': 'true', 'X-Requested-With': 'XMLHttpRequest' },
    });
    const body = await res.json();
    const ml = body.props.member_list;
    return { per: ml.per_page, total: ml.total, last: ml.last_page, n: ml.data.length, id: ml.data[0].id };
  });
  console.log('list', list);
  await browser.close();
}
main().catch((e) => { console.error(e); process.exit(1); });
