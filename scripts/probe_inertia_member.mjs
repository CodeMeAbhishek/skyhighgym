/** GET-only Inertia fetches for member list ids and document/notes pages. */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const OUT = path.resolve('artifacts/gymowl-extract/RUN_20261128_170249/raw/member_detail_probe');

async function inertia(page, url) {
  return page.evaluate(async (u) => {
    const version = document.querySelector('meta[name]') ? null : null;
    const el = document.querySelector('[data-page]');
    let ver = '';
    try { ver = JSON.parse(el.getAttribute('data-page')).version || ''; } catch {}
    const res = await fetch(u, {
      credentials: 'include',
      headers: {
        Accept: 'text/html, application/xhtml+xml',
        'X-Inertia': 'true',
        'X-Inertia-Version': ver,
        'X-Requested-With': 'XMLHttpRequest',
      },
    });
    const text = await res.text();
    return { status: res.status, ctype: res.headers.get('content-type'), text };
  }, url);
}

function summarize(text) {
  let body = null;
  try { body = JSON.parse(text); } catch { return { html: text.slice(0, 180) }; }
  const props = body.props || {};
  const summary = { component: body.component, propKeys: Object.keys(props) };
  for (const [k, v] of Object.entries(props)) {
    if (Array.isArray(v)) summary[k] = { arr: v.length, keys: v[0] && typeof v[0] === 'object' ? Object.keys(v[0]).slice(0, 30) : [] };
    else if (v && typeof v === 'object') summary[k] = Object.keys(v).slice(0, 40);
  }
  return summary;
}

async function main() {
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const pages = browser.contexts().flatMap((c) => c.pages());
  const page = pages.find((p) => p.url().includes('admin.gymowl.in') && !p.url().includes('/login'));
  const urls = [
    'https://admin.gymowl.in/members/list?page=1',
    'https://admin.gymowl.in/members/profile/document?id=831874',
    'https://admin.gymowl.in/members/profile/notes?id=831874',
    'https://admin.gymowl.in/members/profile/health-assesment?id=831874',
  ];
  for (const url of urls) {
    const r = await inertia(page, url);
    const name = url.split('/').slice(-1)[0].replace(/[^\w.-]+/g, '_');
    fs.writeFileSync(path.join(OUT, `inertia_${name}.json`), r.text.slice(0, 2_000_000));
    console.log('\n', r.status, r.ctype, url);
    console.log(JSON.stringify(summarize(r.text)).slice(0, 800));
  }
  await browser.close();
}

main().catch((e) => { console.error(e); process.exit(1); });
