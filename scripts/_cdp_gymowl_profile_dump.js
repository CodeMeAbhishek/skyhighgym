const http = require('http');
const WebSocket = require('ws');

function get(url) {
  return new Promise((res, rej) => {
    http.get(url, (r) => {
      let d = '';
      r.on('data', (c) => (d += c));
      r.on('end', () => res(JSON.parse(d)));
    }).on('error', rej);
  });
}

(async () => {
  const pages = await get('http://127.0.0.1:9222/json');
  const t = pages.find((p) => p.url.includes('admin.gymowl.in/members/profile'));
  if (!t) throw new Error('no gymowl profile target');
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((r, j) => {
    ws.on('open', r);
    ws.on('error', j);
  });
  let id = 1;
  const call = (method, params) =>
    new Promise((resolve, reject) => {
      const mid = id++;
      const onMsg = (data) => {
        const msg = JSON.parse(data.toString());
        if (msg.id === mid) {
          ws.off('message', onMsg);
          if (msg.error) reject(new Error(JSON.stringify(msg.error)));
          else resolve(msg.result);
        }
      };
      ws.on('message', onMsg);
      ws.send(JSON.stringify({ id: mid, method, params }));
    });

  await call('Runtime.enable');
  const expr = `(() => {
    const text = (el) => ((el && (el.innerText || el.textContent)) || '').replace(/\\s+/g, ' ').trim();
    const leftList = document.querySelector('aside ul, .profile-sidebar ul, [class*=sidebar] ul, .left-panel ul, .member-profile-menu, nav ul');
    const leftLinks = Array.from(document.querySelectorAll('a')).map((a) => ({
      href: a.getAttribute('href') || '',
      text: text(a),
    })).filter((x) => x.text);
    const profileLinks = leftLinks.filter((x) =>
      /Edit Profile|Membership|Follow|Payment|Report|Workout|Diet|Document|Attendance|Biometric|Health|Notes|Sale|Member Profile|Client ID/i.test(x.text)
      || /members\\/profile\\//i.test(x.href)
    );
    const tabs = Array.from(document.querySelectorAll('[role=tab]')).map((a) => ({
      text: text(a),
      selected: a.getAttribute('aria-selected') === 'true' || a.classList.contains('active'),
    }));
    const ths = Array.from(document.querySelectorAll('table thead th, .table th')).map((th) => text(th)).filter(Boolean);
    const row = Array.from(document.querySelectorAll('table tbody tr')).slice(0, 2).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => text(td))
    );
    const infoLabels = Array.from(document.querySelectorAll('h5, .info-label, label')).map((el) => text(el)).filter(Boolean);
    return {
      title: document.title,
      url: location.href,
      headings: Array.from(document.querySelectorAll('h1,h2,h3,h4,h5')).map((h) => text(h)).filter(Boolean).slice(0, 50),
      profileLinks: profileLinks.slice(0, 40),
      tabs,
      tableHeaders: ths,
      sampleRows: row,
      leftListPresent: !!leftList,
      avatarAlt: (document.querySelector('img.rounded-circle, .avatar img, aside img') || {}).alt || null,
      clientIdText: text(document.body).match(/Client ID[:\\s]*([A-Za-z0-9-]+)/i)?.[0] || null,
    };
  })()`;

  const r = await call('Runtime.evaluate', {
    expression: expr,
    returnByValue: true,
  });
  console.log(JSON.stringify(r.result.value, null, 2));
  ws.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
