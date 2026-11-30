/** GET-only: ziggy URIs + a members list page that includes ids. */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const OUT = path.resolve('artifacts/gymowl-extract/RUN_20261128_170249/raw/member_detail_probe');

async function main() {
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const pages = browser.contexts().flatMap((c) => c.pages());
  const page = pages.find((p) => p.url().includes('admin.gymowl.in') && !p.url().includes('/login'));
  if (!page) throw new Error('no gymowl page');

  const uris = await page.evaluate(() => {
    const el = document.querySelector('[data-page]');
    const page = JSON.parse(el.getAttribute('data-page'));
    const routes = page.props.ziggy.routes;
    const want = Object.entries(routes).filter(([n]) =>
      /document|note|health|profile|get_member|get-list|members.list|upload/i.test(n)
    );
    return want.map(([name, r]) => ({ name, uri: r.uri, methods: r.methods }));
  });
  fs.writeFileSync(path.join(OUT, 'route_uris.json'), JSON.stringify(uris, null, 2));
  console.log(uris.map((u) => `${u.methods} ${u.uri}`).join('\n'));

  const tries = [
    'members/get-members-list?page=1',
    'members/get-members-list?page=1&per_page=5',
    'member/list?page=1',
  ];
  for (const uri of tries) {
    const result = await page.evaluate(async (u) => {
      const res = await fetch('https://admin.gymowl.in/' + u, {
        credentials: 'include',
        headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
      });
      const text = await res.text();
      return { status: res.status, text: text.slice(0, 1500) };
    }, uri);
    console.log('\nTRY', result.status, uri, result.text.slice(0, 400).replace(/\s+/g, ' '));
  }
  await browser.close();
}

main().catch((e) => { console.error(e); process.exit(1); });
