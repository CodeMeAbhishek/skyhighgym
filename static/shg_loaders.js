/**
 * Global top progress bar + busy buttons for navigations, forms, and downloads.
 * Kept as an external file so HTML parsers cannot corrupt inline <script> content.
 */
(function () {
  var DOWNLOAD_COOKIE = 'shg_file_download';
  var progressWrap = document.getElementById('shg-top-progress');
  var progressBar = progressWrap ? progressWrap.querySelector('.shg-top-progress-bar') : null;
  var progressValue = 0;
  var progressTimer = null;
  var active = false;

  function startProgress() {
    if (!progressWrap || !progressBar) return;
    active = true;
    document.documentElement.classList.add('shg-loading');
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
    document.documentElement.classList.remove('shg-loading');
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

  window.shgStartProgress = startProgress;
  window.shgFinishProgress = finishProgress;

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

  function clearFormBusy(form) {
    if (!form) return;
    form.dataset.submitting = '0';
    form.querySelectorAll('button[type="submit"], input[type="submit"], button.is-loading').forEach(function (btn) {
      clearBusy(btn);
      btn.disabled = false;
    });
    finishProgress();
  }

  function formWouldPassNativeValidation(form) {
    if (!form) return true;
    // Respect both the content attribute and the IDL flag.
    if (form.noValidate || form.getAttribute('novalidate') !== null) return true;
    if (typeof form.checkValidity !== 'function') return true;
    try {
      return !!form.checkValidity();
    } catch (err) {
      return true;
    }
  }

  function releaseBusyIfStillInvalid(form, btn) {
    if (!form) return;
    // Defer past the browser's submit/validation turn so we clear when
    // constraint validation blocked navigation (empty required, step, etc.).
    setTimeout(function () {
      if (btn && btn.dataset.loading === '1' && !formWouldPassNativeValidation(form)) {
        clearFormBusy(form);
        return;
      }
      // Also clear if submit was cancelled by another handler.
      if (form.dataset.submitting !== '1' && btn && btn.dataset.loading === '1') {
        // leave armed — submitting forms keep busy until navigation
      }
    }, 0);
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
    // In-page payment modal (Edit / Add / Collect) — not a full navigation.
    if (a.classList.contains('js-payment-panel')) return false;
    // HTMX / fetch-in-place anchors (present or future).
    if (
      a.hasAttribute('hx-get') ||
      a.hasAttribute('hx-post') ||
      a.hasAttribute('hx-boost') ||
      a.hasAttribute('data-fetch-nav')
    ) {
      return false;
    }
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

  function formIsInPageAjax(form) {
    if (!form) return false;
    if (form.classList.contains('js-busy-skip')) return true;
    if (form.hasAttribute('data-fetch-submit')) return true;
    if (form.classList.contains('js-payment-panel-form')) return true;
    return false;
  }

  window.shgSetBusy = setBusy;
  window.shgClearBusy = clearBusy;

  document.addEventListener(
    'click',
    function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var a = e.target.closest && e.target.closest('a');
      if (!sameOriginNavLink(a)) return;
      // Defer: bubble handlers (modals / fetch panels / lightbox) may preventDefault.
      // Starting progress in capture left the blue bar hanging on those in-page actions.
      setTimeout(function () {
        if (e.defaultPrevented) return;
        startProgress('Loading page...');
      }, 0);
    },
    true
  );

  // Click: only special-case download / no-button forms. Do NOT arm busy here —
  // HTML5 constraint validation blocks the submit event when invalid; arming on
  // click left buttons stuck on "Please wait..." for empty required fields.
  document.addEventListener(
    'click',
    function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var btn = e.target.closest && e.target.closest('button[type="submit"], input[type="submit"]');
      if (!btn) return;
      var form = btn.form || btn.closest('form');
      if (!form || formIsInPageAjax(form)) return;

      if (!formWouldPassNativeValidation(form)) {
        clearFormBusy(form);
        releaseBusyIfStillInvalid(form, btn);
        return;
      }

      if (form.classList.contains('js-busy-on-download')) {
        armDownloadForm(form, btn);
        return;
      }

      if (form.classList.contains('js-busy-no-button')) {
        startProgress('Loading...');
      }
      // Normal forms: busy is armed in the submit listener below.
    },
    true
  );

  // If the browser blocks submit (invalid required field), clear any busy state.
  document.addEventListener(
    'invalid',
    function (e) {
      var field = e.target;
      if (!field || !field.form) return;
      clearFormBusy(field.form);
    },
    true
  );

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || form.tagName !== 'FORM') return;
    // In-page AJAX forms manage their own busy UI (or stay silent).
    if (formIsInPageAjax(form)) return;

    // JS handlers that preventDefault before us must not leave a busy button.
    if (e.defaultPrevented) {
      clearFormBusy(form);
      return;
    }

    if (!formWouldPassNativeValidation(form)) {
      e.preventDefault();
      clearFormBusy(form);
      if (typeof form.reportValidity === 'function') form.reportValidity();
      return;
    }

    var isDownloadBusy = form.classList.contains('js-busy-on-download');
    var skipBtnBusy = form.classList.contains('js-busy-no-button');

    if (form.dataset.submitting === '1') {
      e.preventDefault();
      return;
    }

    var btn = e.submitter || form.querySelector('button[type="submit"], input[type="submit"]');

    if (isDownloadBusy) {
      // Already armed on click for download forms.
      if (btn && btn.dataset.loading !== '1') armDownloadForm(form, btn);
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

    // If another listener preventDefaults after us, release the button.
    setTimeout(function () {
      if (e.defaultPrevented) clearFormBusy(form);
    }, 0);
  });

  // Modal closed mid-submit / after validation → restore buttons.
  document.addEventListener('hidden.bs.modal', function (e) {
    var modal = e.target;
    if (!modal) return;
    modal.querySelectorAll('form').forEach(function (form) {
      clearFormBusy(form);
    });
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
