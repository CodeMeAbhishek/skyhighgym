/**
 * Lane A extract via Comet CDP (GET-only).
 * node scripts/extract_gymowl_cdp.mjs RUN_20261128_170249
 */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const RUN = process.argv[2] || 'RUN_20261128_170249';
const ROOT = path.resolve('artifacts/gymowl-extract', RUN);
const BASE = 'https://admin.gymowl.in';

// Endpoints confirmed to return JSON (not SPA HTML shells)
const ENDPOINTS = [
  { uri: 'gym/get-gym-detail', entity: 'config', paginate: false },
  { uri: 'master/get-configuration-detail', entity: 'config', paginate: false, pageName: 'configuration' },
  { uri: 'members/get-list', entity: 'members', paginate: false },
  { uri: 'master/get-staff-list', entity: 'employees', paginate: false },
  { uri: 'employees/trainer-list', entity: 'employees', paginate: false, pageName: 'trainers' },
  { uri: 'follow-up/type', entity: 'follow_up', paginate: false, pageName: 'types' },
  { uri: 'biometric/list', entity: 'devices', paginate: false },
];

function extractItems(payload) {
  if (!payload) return [];
  if (Array.isArray(payload)) return payload;
  if (typeof payload === 'object') {
    // numeric-key object (JSON array decoded oddly)
    const keys = Object.keys(payload);
    if (keys.length && keys.every((k) => /^\\d+$/.test(k))) {
      return keys.sort((a, b) => Number(a) - Number(b)).map((k) => payload[k]);
    }
    for (const key of ['member_list', 'data', 'members', 'list', 'results', 'payments', 'enquiries', 'followups', 'users']) {
      const val = payload[key];
      if (Array.isArray(val)) return val;
      if (val && Array.isArray(val.data)) return val.data;
    }
  }
  return [];
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function main() {
  fs.mkdirSync(path.join(ROOT, 'logs'), { recursive: true });
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const pages = browser.contexts().flatMap((c) => c.pages());
  const page = pages.find((p) => p.url().includes('admin.gymowl.in'));
  if (!page) {
    console.error('No GymOWl page');
    process.exit(1);
  }
  console.log('Using', page.url());

  const coverage = {};
  for (const ep of ENDPOINTS) {
    const dir = path.join(ROOT, 'raw', ep.entity);
    fs.mkdirSync(dir, { recursive: true });
    const url = `${BASE}/${ep.uri}`;
    const result = await page.evaluate(async (u) => {
      const res = await fetch(u, {
        credentials: 'include',
        headers: {
          Accept: 'application/json, text/plain, */*',
          'X-Requested-With': 'XMLHttpRequest',
        },
      });
      const text = await res.text();
      let body = null;
      try {
        body = JSON.parse(text);
      } catch {
        body = { _raw: text.slice(0, 2000), _html: true };
      }
      return { ok: res.ok, status: res.status, body };
    }, url);

    const fname = ep.pageName ? `${ep.pageName}.json` : 'page_00001.json';
    fs.writeFileSync(path.join(dir, fname), JSON.stringify(result.body, null, 2));
    const items = extractItems(result.body);
    const status = result.body && result.body._html ? 'html_shell' : `http_${result.status}`;
    coverage[`${ep.entity}:${ep.uri}`] = {
      status,
      rows: items.length,
      http: result.status,
    };
    console.log(ep.uri, status, 'rows', items.length);
    await sleep(250);
  }

  fs.writeFileSync(path.join(ROOT, 'logs', 'coverage.json'), JSON.stringify(coverage, null, 2));
  console.log('coverage written');
  await browser.close();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
