/**
 * GET-only resume of GymOWl payment and membership lists via the logged-in Chrome.
 * Writes slim rows only. No save/delete/SMS.
 * node scripts/extract_gymowl_live_lists.mjs
 */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const OUT = path.resolve('artifacts/gymowl-extract/RUN_20261128_170249/raw/live_compare');
const BASE = 'https://admin.gymowl.in';

const JOBS = [
  {
    name: 'payments',
    url: (page) => `${BASE}/payment/list?page=${page}`,
    listKey: 'payment_list',
    component: 'Payment/PaymentList',
    slim(row) {
      return {
        id: row.id,
        invoice_no: row.invoice_no,
        invoice_date: row.invoice_date_str || row.invoice_date || '',
        name: row.name,
        mobile: row.mobile_no,
        total: row.total,
        discount: row.discount,
        paid: row.paid,
        balance: row.balance,
        plan_type: row.plan_type,
        status: row.status,
        membership_id: row.membership_id,
      };
    },
  },
  {
    name: 'memberships',
    url: (page) => `${BASE}/membership/list?page=${page}`,
    listKey: 'membership_list',
    component: 'Memberships/MembershipList',
    slim(row) {
      return {
        id: row.id,
        user_id: row.user_id,
        name: row.name,
        mobile: row.mobile_no,
        duration: row.duration,
        start: row.start_date,
        end: row.end_date,
        start_date: row.start_date,
        end_date: row.end_date,
        status: row.status,
        payment_id: row.user_payment_id,
        trainer: row.trainer,
      };
    },
  },
];

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const page = browser.contexts().flatMap((c) => c.pages()).find((p) => p.url().includes('admin.gymowl.in'));
  if (!page) {
    console.error('No GymOWl page');
    process.exit(2);
  }
  console.log('Using', page.url());

  for (const job of JOBS) {
    const file = path.join(OUT, `${job.name}.jsonl`);
    const statePath = path.join(OUT, `${job.name}.state.json`);
    let state = { nextPage: 1, lastPage: 0, total: 0 };
    if (fs.existsSync(statePath)) {
      state = JSON.parse(fs.readFileSync(statePath, 'utf8'));
    }
    const seen = new Set();
    if (fs.existsSync(file) && state.nextPage > 1) {
      for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
        if (!line.trim()) continue;
        try { seen.add(JSON.parse(line).id); } catch { /* skip */ }
      }
    } else if (state.nextPage <= 1) {
      fs.writeFileSync(file, '');
    }

    while (!state.lastPage || state.nextPage <= state.lastPage) {
      const start = state.nextPage;
      const end = state.lastPage ? Math.min(state.lastPage, start + 39) : start + 39;
      const urls = [];
      for (let n = start; n <= end; n += 1) urls.push(job.url(n));
      const batch = await page.evaluate(async ({ urls, listKey, component }) => {
        const el = document.querySelector('[data-page]');
        let ver = '';
        try { ver = JSON.parse(el.getAttribute('data-page')).version || ''; } catch { /* empty */ }
        const headers = {
          'X-Inertia': 'true',
          'X-Inertia-Version': ver,
          'X-Inertia-Partial-Component': component,
          'X-Inertia-Partial-Data': listKey,
          'X-Requested-With': 'XMLHttpRequest',
        };
        async function one(u) {
          const res = await fetch(u, { credentials: 'include', headers });
          const text = await res.text();
          let body = null;
          try { body = JSON.parse(text); } catch { body = null; }
          const list = body && body.props && body.props[listKey];
          const data = list && Array.isArray(list.data) ? list.data.map((row) => ({
            id: row.id,
            invoice_no: row.invoice_no,
            invoice_date: row.invoice_date_str || row.invoice_date || '',
            name: row.name,
            mobile: row.mobile_no,
            total: row.total,
            discount: row.discount,
            paid: row.paid,
            balance: row.balance,
            plan_type: row.plan_type,
            status: row.status,
            membership_id: row.membership_id,
            user_id: row.user_id,
            duration: row.duration,
            start: row.start_date,
            end: row.end_date,
            trainer: row.trainer,
            payment_id: row.user_payment_id,
          })) : null;
          return { status: res.status, lastPage: list ? list.last_page : 0, total: list ? list.total : 0, data };
        }
        const pages = [];
        for (let i = 0; i < urls.length; i += 8) {
          pages.push(...await Promise.all(urls.slice(i, i + 8).map(one)));
        }
        return pages;
      }, { urls, listKey: job.listKey, component: job.component });

      let bad = false;
      for (const result of batch) {
        if (!result.data) {
          bad = true;
          break;
        }
        state.lastPage = result.lastPage || state.lastPage;
        state.total = result.total || state.total;
        const lines = [];
        for (const row of result.data) {
          if (seen.has(row.id)) continue;
          seen.add(row.id);
          lines.push(JSON.stringify(job.slim(row)));
        }
        if (lines.length) fs.appendFileSync(file, `${lines.join('\n')}\n`);
        state.nextPage += 1;
      }
      fs.writeFileSync(statePath, JSON.stringify(state));
      console.log(job.name, 'page', state.nextPage - 1, '/', state.lastPage, 'rows', seen.size);
      if (bad) {
        console.error(job.name, 'batch failed at', state.nextPage);
        await sleep(800);
      }
    }
    console.log('DONE', job.name, 'rows', seen.size, 'total', state.total);
  }
  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
