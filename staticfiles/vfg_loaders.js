/**
 * Global top progress bar + busy buttons for navigations, forms, and downloads.
 * Kept as an external file so HTML parsers cannot corrupt inline <script> content.
 */
(function () {
  var DOWNLOAD_COOKIE = 'vfg_file_download';
  var progressWrap = document.getElementById('vfg-top-progress');
  var progressBar = progressWrap ? progressWrap.querySelector('.vfg-top-progress-bar') : null;
  var progressValue = 0;
  var progressTimer = null;
  var active = false;

  function startProgress() {
    if (!progressWrap || !progressBar) return;
    active = true;
    document.documentElement.classList.add('vfg-loading');
    progressWrap.classList.add('is-active');
    progressValue = 12;
    progressBar.style.width = progressValue + '%';
    if (progressTimer) clearInterval(progressTimer);
    progressTimer = setInterval(function () {
      if (!active) return;
      progressValue += Math.max(0.4, (90 - progressValue) * 0.045);
      if (progressValue > 90) progressValue = 90;
      progressBar.style.width = progressValue + '%';
    }, 200);
  }

  function finishProgress() {
    active = false;
    document.documentElement.classList.remove('vfg-loading');
    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }
    if (!progressWrap || !progressBar) return;
    progressBar.style.width = '100%';
    setTimeout(function () {
      progressWrap.classList.remove('is-active');
      progressBar.style.width = '0%';
      progressValue = 0;
    }, 180);
  }

  window.vfgStartProgress = startProgress;
  window.vfgFinishProgress = finishProgress;

  window.addEventListener('pageshow', function () {
    finishProgress();
  });

  function setBusy(btn, label) {
    if (!btn) return false;
    if (btn.dataset.loading === '1') return true;
    btn.dataset.loading = '1';
    btn.dataset.originalHtml = btn.innerHTML;
    btn.classList.add('is-loading');
    btn.setAttribute('aria-busy', 'true');
    if (btn.tagName === 'A') {
      btn.setAttribute('aria-disabled', 'true');
    }
    btn.textContent = '';
    var spin = document.createElement('span');
    spin.className = 'btn-spinner';
    spin.setAttribute('aria-hidden', 'true');
    btn.appendChild(spin);
    btn.appendChild(document.createTextNode(label || 'Please wait...'));
    setTimeout(function () {
      if (btn.dataset.loading === '1') btn.disabled = true;
    }, 0);
    return true;
  }

  function clearBusy(btn) {
    if (!btn || btn.dataset.loading !== '1') return;
    btn.dataset.loading = '0';
    btn.disabled = false;
    btn.classList.remove('is-loading');
    btn.removeAttribute('aria-busy');
    btn.removeAttribute('aria-disabled');
    if (btn.dataset.originalHtml) {
      btn.innerHTML = btn.dataset.originalHtml;
    }
  }

  function setStatus(el, text, isDone) {
    if (!el) return;
    el.classList.remove('d-none', 'alert-info', 'alert-success');
    el.classList.add(isDone ? 'alert-success' : 'alert-info');
    el.textContent = text;
  }

  function statusFor(node) {
    if (!node) return null;
    var sel = node.getAttribute('data-busy-status');
    return sel ? document.querySelector(sel) : null;
  }

  function readCookie(name) {
    var raw = String(window.document.cookie || '');
    var parts = raw.split(';');
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i].trim();
      if (p.indexOf(name + '=') === 0) return decodeURIComponent(p.substring(name.length + 1));
    }
    return null;
  }

  function clearDownloadCookie() {
    window.document.cookie = DOWNLOAD_COOKIE + '=; Max-Age=0; path=/; SameSite=Lax';
  }

  function watchDownload(btn, statusEl, opts) {
    opts = opts || {};
    if (btn.dataset.downloadWatch === '1') return;
    btn.dataset.downloadWatch = '1';
    var timeoutMs = opts.timeoutMs || 120000;
    var started = Date.now();
    clearDownloadCookie();
    startProgress(opts.progressText || 'Preparing download...');
    var timer = setInterval(function () {
      if (readCookie(DOWNLOAD_COOKIE) === '1') {
        clearInterval(timer);
        btn.dataset.downloadWatch = '0';
        clearDownloadCookie();
        clearBusy(btn);
        finishProgress();
        setStatus(statusEl, opts.doneText || 'Download started. Check your browser downloads.', true);
        return;
      }
      if (Date.now() - started > timeoutMs) {
        clearInterval(timer);
        btn.dataset.downloadWatch = '0';
        clearBusy(btn);
        finishProgress();
        setStatus(
          statusEl,
          opts.timeoutText || 'Still working or the download may have started. Check downloads, or try again.',
          false
        );
      }
    }, 400);
  }

  function armDownloadForm(form, btn) {
    if (!form || !btn) return;
    var label = btn.getAttribute('data-loading-text') || 'Please wait...';
    setBusy(btn, label);
    var statusEl = statusFor(form);
    setStatus(
      statusEl,
      form.getAttribute('data-busy-message') || 'Generating file... this can take a minute.',
      false
    );
    watchDownload(btn, statusEl, {
      progressText: form.getAttribute('data-busy-message') || 'Generating file...',
      doneText: form.getAttribute('data-busy-done') || 'Download started. Check your browser downloads.',
      timeoutText:
        form.getAttribute('data-busy-timeout') ||
        'Still working or the download may have started. Check downloads, or try again.',
    });
    form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(function (other) {
      if (other !== btn) {
        setTimeout(function () {
          other.disabled = true;
        }, 0);
      }
    });
  }

  function sameOriginNavLink(a) {
    if (!a || !a.getAttribute) return false;
    if (a.classList.contains('js-busy-on-download')) return false;
    if (a.hasAttribute('download')) return false;
    if (a.getAttribute('target') === '_blank') return false;
    if (a.getAttribute('data-bs-toggle') || a.getAttribute('data-bs-target')) return false;
    if (a.getAttribute('data-toggle') || a.getAttribute('data-target')) return false;
    if (a.classList.contains('dropdown-toggle')) return false;
    if (a.classList.contains('js-busy-skip')) return false;
    var href = a.getAttribute('href');
    if (
      !href ||
      href === '#' ||
      href.indexOf('javascript:') === 0 ||
      href.indexOf('mailto:') === 0 ||
      href.indexOf('tel:') === 0
    ) {
      return false;
    }
    if (href.charAt(0) === '#') return false;
    try {
      var url = new URL(href, window.location.href);
      if (url.origin !== window.location.origin) return false;
      if (url.pathname === window.location.pathname && url.search === window.location.search && url.hash) {
        return false;
      }
    } catch (err) {
      return false;
    }
    return true;
  }

  window.vfgSetBusy = setBusy;
  window.vfgClearBusy = clearBusy;

  document.addEventListener(
    'click',
    function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var a = e.target.closest && e.target.closest('a');
      if (!sameOriginNavLink(a)) return;
      startProgress('Loading page...');
    },
    true
  );

  document.addEventListener(
    'click',
    function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var btn = e.target.closest && e.target.closest('button[type="submit"], input[type="submit"]');
      if (!btn) return;
      var form = btn.form || btn.closest('form');
      if (!form || form.classList.contains('js-busy-skip')) return;

      if (form.classList.contains('js-busy-on-download')) {
        armDownloadForm(form, btn);
        return;
      }

      if (form.classList.contains('js-busy-no-button')) {
        startProgress('Loading...');
        return;
      }

      var method = (form.getAttribute('method') || 'get').toLowerCase();
      var label = btn.getAttribute('data-loading-text') || (method === 'post' ? 'Please wait...' : 'Loading...');
      setBusy(btn, label);
      startProgress(method === 'post' ? 'Saving...' : 'Loading...');
    },
    true
  );

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || form.tagName !== 'FORM') return;
    if (e.defaultPrevented) return;
    if (form.classList.contains('js-busy-skip')) return;

    var isDownloadBusy = form.classList.contains('js-busy-on-download');
    var skipBtnBusy = form.classList.contains('js-busy-no-button');

    if (form.dataset.submitting === '1') {
      e.preventDefault();
      return;
    }

    var btn = e.submitter || form.querySelector('button[type="submit"], input[type="submit"]');

    if (isDownloadBusy) {
      if (btn) armDownloadForm(form, btn);
      form.dataset.submitting = '1';
      var resetSubmitting = setInterval(function () {
        if (!btn || btn.dataset.loading !== '1') {
          form.dataset.submitting = '0';
          clearInterval(resetSubmitting);
        }
      }, 400);
      return;
    }

    var method = (form.getAttribute('method') || 'get').toLowerCase();
    startProgress(method === 'post' ? 'Saving...' : 'Loading...');

    if (btn && !skipBtnBusy) {
      var label = btn.getAttribute('data-loading-text') || (method === 'post' ? 'Please wait...' : 'Loading...');
      setBusy(btn, label);
      form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(function (other) {
        if (other !== btn) {
          setTimeout(function () {
            other.disabled = true;
          }, 0);
        }
      });
    }
    form.dataset.submitting = '1';
  });

  document.addEventListener(
    'click',
    function (e) {
      var link = e.target.closest && e.target.closest('a.js-busy-on-download');
      if (!link || link.dataset.loading === '1') return;
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;

      var label = link.getAttribute('data-loading-text') || 'Preparing download...';
      setBusy(link, label);
      var statusEl = statusFor(link);
      setStatus(statusEl, link.getAttribute('data-busy-message') || 'Preparing download...', false);
      watchDownload(link, statusEl, {
        progressText: link.getAttribute('data-busy-message') || 'Preparing download...',
        doneText: link.getAttribute('data-busy-done') || 'Download started. Check your browser downloads.',
        timeoutMs: 90000,
      });
    },
    true
  );
})();
