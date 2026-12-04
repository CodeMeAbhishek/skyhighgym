/**
 * WhatsApp-style enlarge for member photos marked [data-shg-photo-zoom].
 * Optional: data-full-src (large image), data-caption (name under photo).
 */
(function () {
  'use strict';

  var overlay = null;
  var imgEl = null;
  var captionEl = null;
  var lastFocus = null;

  function ensureOverlay() {
    if (overlay) return overlay;
    overlay = document.createElement('div');
    overlay.className = 'shg-photo-lb';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Member photo');
    overlay.hidden = true;
    overlay.innerHTML =
      '<button type="button" class="shg-photo-lb__close" aria-label="Close photo">' +
      '<i class="fas fa-times" aria-hidden="true"></i></button>' +
      '<div class="shg-photo-lb__stage">' +
      '<img class="shg-photo-lb__img" alt="">' +
      '<p class="shg-photo-lb__caption d-none"></p>' +
      '</div>';
    document.body.appendChild(overlay);
    imgEl = overlay.querySelector('.shg-photo-lb__img');
    captionEl = overlay.querySelector('.shg-photo-lb__caption');

    overlay.querySelector('.shg-photo-lb__close').addEventListener('click', function (e) {
      e.stopPropagation();
      close();
    });
    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) close();
    });
    return overlay;
  }

  function open(src, caption) {
    if (!src) return;
    ensureOverlay();
    lastFocus = document.activeElement;
    imgEl.src = src;
    imgEl.alt = caption ? ('Photo of ' + caption) : 'Member photo';
    if (caption) {
      captionEl.textContent = caption;
      captionEl.classList.remove('d-none');
    } else {
      captionEl.textContent = '';
      captionEl.classList.add('d-none');
    }
    overlay.hidden = false;
    requestAnimationFrame(function () {
      overlay.classList.add('is-open');
    });
    document.body.style.overflow = 'hidden';
    overlay.querySelector('.shg-photo-lb__close').focus();
  }

  function close() {
    if (!overlay || !overlay.classList.contains('is-open')) return;
    overlay.classList.remove('is-open');
    document.body.style.overflow = '';
    window.setTimeout(function () {
      if (!overlay.classList.contains('is-open')) {
        overlay.hidden = true;
        if (imgEl) imgEl.removeAttribute('src');
      }
    }, 200);
    if (lastFocus && typeof lastFocus.focus === 'function') {
      try {
        lastFocus.focus();
      } catch (e) {}
    }
    lastFocus = null;
  }

  function fromTrigger(el) {
    var src = el.getAttribute('data-full-src') || el.getAttribute('src') || '';
    var caption = el.getAttribute('data-caption') || el.getAttribute('alt') || '';
    open(src, caption.trim());
  }

  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-shg-photo-zoom]');
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    fromTrigger(el);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && overlay && overlay.classList.contains('is-open')) {
      e.preventDefault();
      close();
      return;
    }
    if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.matches('[data-shg-photo-zoom]')) {
      e.preventDefault();
      fromTrigger(e.target);
    }
  });

  window.SHGPhotoLightbox = { open: open, close: close };
})();
