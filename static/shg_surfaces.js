/**
 * SHG surface helpers — keep Options menus usable inside .table-responsive.
 * Wheel/touch on an open .shg-actions-menu must not scroll the history table.
 */
(function () {
  'use strict';

  function isOpenActionsMenu(el) {
    return el && el.classList && el.classList.contains('shg-actions-menu') && el.classList.contains('show');
  }

  function menuFromEvent(e) {
    var t = e.target;
    if (!t || !t.closest) return null;
    var menu = t.closest('.shg-actions-menu');
    return isOpenActionsMenu(menu) ? menu : null;
  }

  // Capture phase: stop the scrollable table ancestor from receiving the gesture.
  document.addEventListener(
    'wheel',
    function (e) {
      if (menuFromEvent(e)) e.stopPropagation();
    },
    { capture: true, passive: true }
  );

  document.addEventListener(
    'touchmove',
    function (e) {
      if (menuFromEvent(e)) e.stopPropagation();
    },
    { capture: true, passive: true }
  );

  /* overflow:auto on a table also clips overflow-y, so a row menu opened
     inside .table-responsive is cut off. Park it on the page while open. */
  function clipsOverflow(node) {
    var style = window.getComputedStyle(node);
    return /(auto|scroll|hidden|clip)/.test(style.overflowX + style.overflowY);
  }

  document.addEventListener('show.bs.dropdown', function (event) {
    var toggle = event.target;
    if (!toggle || !toggle.parentElement) return;
    var menu = toggle.parentElement.querySelector('.dropdown-menu');
    if (!menu || menu.parentElement === document.body) return;
    var box = menu.parentElement;
    var clipped = false;
    while (box && box !== document.body) {
      if (clipsOverflow(box)) {
        clipped = true;
        break;
      }
      box = box.parentElement;
    }
    if (!clipped) return;
    menu._shgHome = menu.parentElement;
    toggle._shgMenu = menu;
    document.body.appendChild(menu);
  });

  document.addEventListener('hidden.bs.dropdown', function (event) {
    var toggle = event.target;
    var menu = toggle && toggle._shgMenu;
    if (!menu || !menu._shgHome) return;
    menu._shgHome.appendChild(menu);
    toggle._shgMenu = null;
  });
})();
