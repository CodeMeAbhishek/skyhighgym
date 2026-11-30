/**
 * SHG Light / Dark theme — persists to localStorage; syncs radios + document attrs.
 */
(function () {
  'use strict';

  var STORAGE_KEY = 'shg-theme';

  function normalize(theme) {
    return theme === 'dark' ? 'dark' : 'light';
  }

  function readStored() {
    try {
      var stored = localStorage.getItem(STORAGE_KEY);
      if (stored === 'dark' || stored === 'light') return stored;
    } catch (e) { /* private mode */ }
    // Match head boot script: unset → light (do not infer from prefers-color-scheme).
    return 'light';
  }

  function applyTheme(theme, persist) {
    var t = normalize(theme);
    var current = document.documentElement.getAttribute('data-theme');
    if (current !== t) {
      document.documentElement.setAttribute('data-theme', t);
      document.documentElement.setAttribute('data-bs-theme', t);
    }
    if (persist !== false) {
      try {
        localStorage.setItem(STORAGE_KEY, t);
      } catch (e) { /* private mode */ }
    }
    document.querySelectorAll('input[name="shg-theme"]').forEach(function (input) {
      input.checked = input.value === t;
      input.setAttribute('aria-checked', input.checked ? 'true' : 'false');
    });
  }

  function bindRadios() {
    document.querySelectorAll('input[name="shg-theme"]').forEach(function (input) {
      input.disabled = false;
      input.removeAttribute('disabled');
      input.addEventListener('change', function () {
        if (input.checked) applyTheme(input.value, true);
      });
    });
    // Sync radios only; attrs already set by head boot with the same rules.
    applyTheme(readStored(), false);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindRadios);
  } else {
    bindRadios();
  }

  window.SHGTheme = {
    apply: applyTheme,
    current: function () {
      return document.documentElement.getAttribute('data-theme') || 'light';
    },
  };
})();
