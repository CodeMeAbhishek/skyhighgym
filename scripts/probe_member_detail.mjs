/**
 * GET-only probe of one GymOWl member profile via the already-open CDP session.
 * Does not click Save / Delete / SMS.
 */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const ID = process.argv[2] || '831874';
const OUT = path.resolve('artifacts/gymowl-extract/RUN_20261128_170249/raw/member_detail_probe');
fs.mkdirSync(OUT, { recursive: true });

const CANDIDATES = [
  `members/get-member-detail?id=${ID}`,
  `members/get-member-detail?user_id=${ID}`,
  `members/detail?id=${ID}`,
  `members/get-profile?id=${ID}`,
  `members/profile-detail?id=${ID}`,
  `members/get-documents?id=${ID}`,
  `members/documents?id=${ID}`,
  `members/get-member-documents?id=${ID}`,
  `members/notes?id=${ID}`,
  `members/get-notes?id=${ID}`,
];

function keysOf(body) {
  if (!body || typeof body !== 'object') return typeof body;
  if (Array.isArray(body)) return { array: body.length, itemKeys: body[0] && typeof body[0] === 'object' ? Object.keys(body[0]) : [] };
  const out = {};
  for (const k of Object.keys(body)) {
    const v = body[k];
    if (v && typeof v === 'object' && !Array.isArray(v)) out[k] = Object.keys(v).slice(0, 80);
    else if (Array.isArray(v)) out[k] = `arr:${v.length}`;
    else out[k] = typeof v;
  }
  return out;
}

async function main() {
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const pages = browser.contexts().flatMap((c) => c.pages());
  const page = pages.find((p) => p.url().includes('admin.gymowl.in') && !p.url().includes('/login'));
  if (!page) {
    console.error('No logged-in GymOWl page. Open tabs:', pages.map((p) => p.url()));
    await browser.close();
    process.exit(1);
  }
  console.log('Using', page.url());

  const routes = await page.evaluate(() => {
    const el = document.querySelector('[data-page]');
    if (!el) return [];
    try {
      const page = JSON.parse(el.getAttribute('data-page'));
      const routes = page?.props?.ziggy?.routes || {};
      return Object.keys(routes).filter((n) => /member|document|photo|note|health|diet|workout|attendance/i.test(n));
    } catch {
      return [];
    }
  });
  console.log('routes', routes.length);
  fs.writeFileSync(path.join(OUT, 'route_names.json'), JSON.stringify(routes, null, 2));

  for (const uri of CANDIDATES) {
    const url = `https://admin.gymowl.in/${uri}`;
    const result = await page.evaluate(async (u) => {
      const res = await fetch(u, {
        credentials: 'include',
        headers: { Accept: 'application/json, text/plain, */*', 'X-Requested-With': 'XMLHttpRequest' },
      });
      const text = await res.text();
      return { status: res.status, contentType: res.headers.get('content-type'), text: text.slice(0, 400000) };
    }, url);
    const safe = uri.replace(/[^\w.-]+/g, '_');
    let body = null;
    try { body = JSON.parse(result.text); } catch { body = { _html: result.text.slice(0, 200) }; }
    fs.writeFileSync(path.join(OUT, `${safe}.json`), JSON.stringify(body, null, 2));
    console.log(result.status, result.contentType, uri, JSON.stringify(keysOf(body)).slice(0, 500));
  }
  await browser.close();
}

main().catch((e) => { console.error(e); process.exit(1); });
