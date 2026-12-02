/**
 * Show method-specific payment fields and remaining-balance due date.
 * Expects wrappers with [data-field="<name>"] inside optional root element.
 */
(function (global) {
  var METHOD_EXTRAS = {
    CARD: ['card_type', 'approve_code', 'transaction_id'],
    UPI: ['upi_or_ref', 'transaction_id'],
    ONLINE: ['upi_or_ref', 'transaction_id'],
    WALLET: ['upi_or_ref', 'transaction_id'],
    BANK_TRANSFER: ['bank_name', 'transaction_id'],
    CHEQUE: ['cheque_number', 'bank_name'],
    CASH: [],
    OTHER: [],
    '': [],
  };

  var ALL_METHOD_FIELDS = [
    'transaction_id',
    'bank_name',
    'cheque_number',
    'approve_code',
    'card_type',
    'upi_or_ref',
  ];

  function parseMoney(el) {
    if (!el || el.value === '') return 0;
    var n = parseFloat(el.value);
    return isNaN(n) ? 0 : n;
  }

  function fieldWrappers(root, name) {
    return (root || document).querySelectorAll('[data-field="' + name + '"]');
  }

  function setWrapperVisible(wrap, visible) {
    wrap.style.display = visible ? '' : 'none';
    if (!visible) {
      wrap.querySelectorAll('input, select, textarea').forEach(function (input) {
        if (input.type === 'checkbox' || input.type === 'radio') return;
        if (input.type === 'select-one') {
          input.selectedIndex = 0;
        } else {
          input.value = '';
        }
      });
    }
  }

  function syncMethodExtras(methodEl, root) {
    if (!methodEl) return;
    var method = (methodEl.value || '').toUpperCase();
    var show = METHOD_EXTRAS[method];
    if (!show) show = METHOD_EXTRAS[''];
    var showSet = {};
    show.forEach(function (n) {
      showSet[n] = true;
    });
    ALL_METHOD_FIELDS.forEach(function (name) {
      fieldWrappers(root, name).forEach(function (wrap) {
        setWrapperVisible(wrap, !!showSet[name]);
      });
    });
  }

  function syncRemDueDate(remEl, root) {
    var rem = parseMoney(remEl);
    var visible = rem > 0.00001;
    fieldWrappers(root, 'rem_amount_due_date').forEach(function (wrap) {
      setWrapperVisible(wrap, visible);
    });
  }

  function initPaymentExtras(options) {
    options = options || {};
    var root = options.root
      ? (typeof options.root === 'string'
          ? document.querySelector(options.root)
          : options.root)
      : document;
  if (!root) root = document;

    var methodEl = options.methodEl || document.getElementById(options.methodId || 'id_payment_method');
    var remEl = options.remEl || document.getElementById(options.remId || 'id_rem_amount');

    function refresh() {
      syncMethodExtras(methodEl, root);
      syncRemDueDate(remEl, root);
    }

    if (methodEl) methodEl.addEventListener('change', refresh);
    if (remEl) remEl.addEventListener('input', function () {
      syncRemDueDate(remEl, root);
    });

    refresh();
    return { refresh: refresh };
  }

  global.shgInitPaymentExtras = initPaymentExtras;
  global.shgSyncPaymentMethodExtras = syncMethodExtras;
  global.shgSyncRemDueDate = syncRemDueDate;
})(typeof window !== 'undefined' ? window : globalThis);