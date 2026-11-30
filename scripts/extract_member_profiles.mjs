/**
 * GET-only extract of GymOWl member profiles (address, photo URL, docs, notes, health).
 * Uses the already logged-in Chrome at http://127.0.0.1:9222.
 * Does not POST, save, delete, or send SMS.
 */
import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const ROOT = path.resolve('artifacts/gymowl-extract/RUN_20261128_170249');
const OUT_DIR = path.join(ROOT, 'raw', 'member_profiles');
const OUT_FILE = path.join(OUT_DIR, 'profiles.jsonl');
const IDS_FILE = path.join(OUT_DIR, 'ids.json');
const DROP = ['api_token', 'otp', 'reset_password_token', 'device_token', 'password'];
const MAX = Number(process.env.PROFILE_MAX || process.argv[2] || 0);
const PAGE_MAX = Number(process.env.PAGE_MAX || process.argv[3] || 0);

function slimMember(m) {
  if (!m || typeof m !== 'object') return null;
  const copy = { ...m };
  for (const k of DROP) delete copy[k];
  return copy;
}

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
  const page = browser.contexts().flatMap((c) => c.pages()).find(
    (p) => p.url().includes('admin.gymowl.in') && !p.url().includes('/login'),
  );
  if (!page) throw new Error('No logged-in GymOWl tab on CDP 9222');
  console.log('Using', page.url());

  const ver = await page.evaluate(() => {
    const el = document.querySelector('[data-page]');
    return el ? (JSON.parse(el.getAttribute('data-page')).version || '') : '';
  });

  let idState = { ids: [], lastPage: 0, pageCount: 0, complete: false };
  if (fs.existsSync(IDS_FILE)) {
    const parsed = JSON.parse(fs.readFileSync(IDS_FILE, 'utf8'));
    if (Array.isArray(parsed)) idState = { ids: parsed, lastPage: 0, pageCount: 0, complete: true };
    else idState = parsed;
  }
  let unique = idState.ids;
  if (!idState.complete) {
  const ids = idState.ids.slice();
  let pageNo = (idState.lastPage || 0) + 1;
  let last = idState.pageCount || pageNo;
  let pagesThisRun = 0;
  while (pageNo <= last) {
    if (PAGE_MAX && pagesThisRun >= PAGE_MAX) break;
    const pack = await page.evaluate(async ({ pageNo, ver }) => {
      const res = await fetch(`https://admin.gymowl.in/members/list?page=${pageNo}`, {
        credentials: 'include',
        headers: {
          Accept: 'text/html, application/xhtml+xml',
          'X-Inertia': 'true',
          'X-Inertia-Version': ver,
          'X-Requested-With': 'XMLHttpRequest',
        },
      });
      const text = await res.text();
      let body;
      try { body = JSON.parse(text); } catch { return { error: text.slice(0, 120), status: res.status }; }
      const ml = body.props.member_list;
      return {
        last: ml.last_page,
        total: ml.total,
        ids: ml.data.map((r) => r.id),
      };
    }, { pageNo, ver });
    if (pack.error) throw new Error(`list page ${pageNo}: ${pack.error}`);
    last = pack.last;
    ids.push(...pack.ids);
    idState = { ids: [...new Set(ids)], lastPage: pageNo, pageCount: last, complete: false };
    if (pageNo === 1 || pageNo % 20 === 0) {
      console.log('list page', pageNo, '/', last, 'ids', idState.ids.length, 'total', pack.total);
      fs.writeFileSync(IDS_FILE, JSON.stringify(idState));
    }
    pageNo += 1;
    pagesThisRun += 1;
  }
  unique = [...new Set(ids)];
  const finished = pageNo > last;
  idState = { ids: unique, lastPage: finished ? last : pageNo - 1, pageCount: last, complete: finished };
  fs.writeFileSync(IDS_FILE, JSON.stringify(idState));
  console.log('unique ids', unique.length);
  }

  const seen = new Set();
  if (fs.existsSync(OUT_FILE)) {
    for (const line of fs.readFileSync(OUT_FILE, 'utf8').split('\n')) {
      if (!line.trim()) continue;
      try { seen.add(JSON.parse(line).id); } catch { /* skip */ }
    }
  }
  const pending = unique.filter((id) => !seen.has(id));
  const todo = MAX > 0 ? pending.slice(0, MAX) : pending;
  console.log('pending', pending.length, 'this run', todo.length);

  const fd = fs.openSync(OUT_FILE, 'a');
  let done = 0;
  let withPhoto = 0;
  let withAddress = 0;
  let withDoc = 0;
  const batchSize = 4;
  for (let i = 0; i < todo.length; i += batchSize) {
    const batch = todo.slice(i, i + batchSize);
    const rows = await page.evaluate(async ({ batch, ver }) => {
      const drop = ['api_token', 'otp', 'reset_password_token', 'device_token', 'password'];
      function slim(m) {
        if (!m || typeof m !== 'object') return null;
        const c = { ...m };
        for (const k of drop) delete c[k];
        return c;
      }
      async function partial(url, component, only) {
        const res = await fetch(url, {
          credentials: 'include',
          headers: {
            Accept: 'text/html, application/xhtml+xml',
            'X-Inertia': 'true',
            'X-Inertia-Version': ver,
            'X-Inertia-Partial-Component': component,
            'X-Inertia-Partial-Data': only,
            'X-Requested-With': 'XMLHttpRequest',
          },
        });
        const text = await res.text();
        try { return { status: res.status, body: JSON.parse(text) }; }
        catch { return { status: res.status, error: text.slice(0, 80) }; }
      }
      const out = [];
      for (const id of batch) {
        const [doc, notes, health] = await Promise.all([
          partial(`https://admin.gymowl.in/members/profile/document?id=${id}`, 'Members/MemberDocument', 'member'),
          partial(`https://admin.gymowl.in/members/profile/notes?id=${id}`, 'Members/MemberNotes', 'notes'),
          partial(`https://admin.gymowl.in/members/profile/health-assesment?id=${id}`, 'Members/MemberHealthAssesment', 'user_health_assesment'),
        ]);
        out.push({
          id,
          status: doc.status,
          error: doc.error || null,
          member: slim(doc.body?.props?.member),
          notes: notes.body?.props?.notes ?? null,
          health: health.body?.props?.user_health_assesment ?? null,
        });
      }
      return out;
    }, { batch, ver });

    for (const row of rows) {
      fs.writeSync(fd, JSON.stringify(row) + '\n');
      const m = row.member || {};
      if (m.profile_pic) withPhoto += 1;
      if (m.address) withAddress += 1;
      if (m.aadhar_file || m.vaccine_file) withDoc += 1;
      done += 1;
    }
    if (done % 20 === 0 || done === todo.length) {
      console.log('profiles', done, '/', todo.length, 'address', withAddress, 'photo', withPhoto, 'docs', withDoc);
    }
  }
  fs.closeSync(fd);
  fs.writeFileSync(path.join(OUT_DIR, 'summary.json'), JSON.stringify({
    ids: unique.length, done, withAddress, withPhoto, withDoc,
  }, null, 2));
  console.log('wrote', OUT_FILE);
  await browser.close();
}

main().catch((e) => { console.error(e); process.exit(1); });
