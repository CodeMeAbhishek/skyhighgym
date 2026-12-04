/**
 * Live member typeahead for any input with [data-member-live-search].
 *
 * data-member-live-enter="profile"  → Enter opens highlighted match (default)
 * data-member-live-enter="submit"   → Enter submits the form (list filters);
 *                                     click / Alt+Enter still opens the match
 * data-member-live-dest="profile|workout|diet" → destination URL kind
 * data-member-live-min="2"          → min chars before fetch
 * data-member-live-url              → endpoint override
 * data-member-live-create-sale="/members/add/") → empty phone search shows Create a sale
 */
(function () {
  'use strict';

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function digitsOnly(q) {
    return String(q == null ? '' : q).replace(/\D/g, '');
  }

  function looksLikePhone(q) {
    return digitsOnly(q).length >= 7;
  }

  function createSaleHref(base, q) {
    if (!base) return '';
    var sep = base.indexOf('?') >= 0 ? '&' : '?';
    return base + sep + 'phone=' + encodeURIComponent(String(q || '').trim());
  }

  function statusClass(status) {
    var s = (status || '').toLowerCase();
    if (s === 'active') return 'text-success';
    if (s.indexOf('expir') !== -1) return 'text-warning';
    if (s.indexOf('frozen') !== -1) return 'text-info';
    if (s) return 'text-secondary';
    return 'text-muted';
  }

  function formatEnd(iso) {
    if (!iso) return '';
    var parts = String(iso).split('-');
    if (parts.length !== 3) return iso;
    var months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    var mi = parseInt(parts[1], 10) - 1;
    return parts[2] + ' ' + (months[mi] || parts[1]) + ' ' + parts[0];
  }

  function wrapInput(input) {
    if (input.closest('.shg-mls')) return input.closest('.shg-mls');
    var wrap = document.createElement('div');
    wrap.className = 'shg-mls';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    return wrap;
  }

  function attach(input) {
    if (!input || input.dataset.mlsBound === '1') return;
    input.dataset.mlsBound = '1';

    var enterMode = (input.getAttribute('data-member-live-enter') || 'profile').toLowerCase();
    var dest = (input.getAttribute('data-member-live-dest') || 'profile').toLowerCase();
    var createSaleBase = (input.getAttribute('data-member-live-create-sale') || '').trim();
    var minChars = parseInt(input.getAttribute('data-member-live-min') || '2', 10);
    if (isNaN(minChars) || minChars < 1) minChars = 2;
    var endpoint =
      input.getAttribute('data-member-live-url') ||
      window.SHG_MEMBER_LIVE_SEARCH_URL ||
      '/members/search/live/';

    input.setAttribute('autocomplete', 'off');
    input.setAttribute('autocorrect', 'off');
    input.setAttribute('spellcheck', 'false');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-haspopup', 'listbox');
    input.setAttribute('aria-expanded', 'false');

    var wrap = wrapInput(input);
    var panel = document.createElement('div');
    panel.className = 'shg-mls__panel d-none';
    panel.setAttribute('role', 'listbox');
    panel.setAttribute('aria-label', 'Member matches');
    panel.hidden = true;
    wrap.appendChild(panel);
    input.setAttribute('aria-controls', (panel.id = 'shgMlsPanel' + Math.random().toString(36).slice(2, 9)));

    var timer = null;
    var seq = 0;
    var activeIndex = -1;
    var items = [];

    function setOpen(open) {
      panel.classList.toggle('d-none', !open);
      panel.hidden = !open;
      input.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (!open) activeIndex = -1;
    }

    function syncActive() {
      var links = panel.querySelectorAll('[data-live-index]');
      links.forEach(function (el) {
        var i = Number(el.getAttribute('data-live-index'));
        el.classList.toggle('is-active', i === activeIndex);
        el.setAttribute('aria-selected', i === activeIndex ? 'true' : 'false');
        if (i === activeIndex) {
          try {
            el.scrollIntoView({ block: 'nearest' });
          } catch (e) {}
        }
      });
    }

    function footerHint() {
      if (enterMode === 'submit') {
        return 'Click a row for profile · Enter filters the list · Esc closes';
      }
      return 'Enter opens match · Shift+Enter submits search · Esc closes';
    }

    function renderResults(rows, q) {
      items = rows || [];
      activeIndex = items.length ? 0 : -1;
      if (!items.length) {
        var emptyHtml =
          '<div class="shg-mls__empty" role="status">No members match “' +
          escapeHtml(q) +
          '”.</div>';
        if (createSaleBase && looksLikePhone(q)) {
          emptyHtml +=
            '<a class="shg-mls__create" href="' +
            escapeHtml(createSaleHref(createSaleBase, q)) +
            '">' +
            '<span class="shg-mls__create-title">Create a sale</span>' +
            '<span class="shg-mls__create-meta">Open new sale with ' +
            escapeHtml(String(q || '').trim()) +
            '</span></a>';
        }
        panel.innerHTML =
          emptyHtml +
          '<div class="shg-mls__footer">' +
          footerHint() +
          '</div>';
        setOpen(true);
        return;
      }
      var list = items
        .map(function (row, i) {
          var meta = [row.reg_no, row.phone].filter(Boolean).join(' · ');
          var packBits = [row.package, row.status ? formatEnd(row.end_date) : '']
            .filter(Boolean)
            .join(' · ');
          return (
            '<a class="shg-mls__item" role="option" href="' +
            escapeHtml(row.url) +
            '" data-live-index="' +
            i +
            '" aria-selected="' +
            (i === 0 ? 'true' : 'false') +
            '">' +
            '<div class="shg-mls__name">' +
            escapeHtml(row.name) +
            '</div>' +
            (meta ? '<div class="shg-mls__meta">' + escapeHtml(meta) + '</div>' : '') +
            '<div class="shg-mls__meta">' +
            (row.status
              ? '<span class="shg-mls__status ' +
                statusClass(row.status) +
                '">' +
                escapeHtml(row.status) +
                '</span>'
              : '<span class="text-muted">No membership</span>') +
            (packBits ? ' · ' + escapeHtml(packBits) : '') +
            '</div></a>'
          );
        })
        .join('');
      panel.innerHTML =
        '<div class="shg-mls__list" role="presentation">' +
        list +
        '</div>' +
        '<div class="shg-mls__footer">' +
        footerHint() +
        '</div>';
      setOpen(true);
      syncActive();
    }

    function renderHint(msg) {
      items = [];
      activeIndex = -1;
      panel.innerHTML = '<div class="shg-mls__hint" role="status">' + escapeHtml(msg) + '</div>';
      setOpen(true);
    }

    function fetchLive(q) {
      var my = ++seq;
      var url =
        endpoint +
        (endpoint.indexOf('?') >= 0 ? '&' : '?') +
        'q=' +
        encodeURIComponent(q) +
        '&limit=10&dest=' +
        encodeURIComponent(dest);
      fetch(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
        .then(function (r) {
          if (!r.ok) throw new Error('search failed');
          return r.json();
        })
        .then(function (data) {
          if (my !== seq) return;
          if ((input.value || '').trim() !== q) return;
          renderResults(data.results || [], q);
        })
        .catch(function () {
          if (my !== seq) return;
          renderHint('Could not load live results. Use Search for the full list.');
        });
    }

    function schedule() {
      var q = (input.value || '').trim();
      if (timer) clearTimeout(timer);
      if (q.length < minChars) {
        seq += 1;
        setOpen(false);
        panel.innerHTML = '';
        return;
      }
      timer = setTimeout(function () {
        fetchLive(q);
      }, 220);
    }

    input.addEventListener('input', schedule);
    input.addEventListener('focus', function () {
      var q = (input.value || '').trim();
      if (q.length >= minChars) {
        if (panel.innerHTML) setOpen(true);
        else schedule();
      }
    });

    input.addEventListener('keydown', function (e) {
      if (panel.hidden || panel.classList.contains('d-none')) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (!items.length) return;
        activeIndex = (activeIndex + 1) % items.length;
        syncActive();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (!items.length) return;
        activeIndex = (activeIndex - 1 + items.length) % items.length;
        syncActive();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
      } else if (e.key === 'Enter' && activeIndex >= 0 && items[activeIndex] && !e.shiftKey) {
        if (enterMode === 'submit' && !(e.altKey || e.ctrlKey || e.metaKey)) {
          setOpen(false);
          return;
        }
        e.preventDefault();
        window.location.href = items[activeIndex].url;
      }
    });

    document.addEventListener('click', function (e) {
      if (!wrap.contains(e.target)) setOpen(false);
    });
  }

  function init(root) {
    var scope = root || document;
    scope.querySelectorAll('[data-member-live-search]').forEach(attach);
  }

  window.SHGMemberLiveSearch = { init: init, attach: attach };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      init();
    });
  } else {
    init();
  }
})();
