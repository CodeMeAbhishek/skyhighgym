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
})();
