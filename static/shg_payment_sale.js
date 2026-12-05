/**
 * Shared payment calculator — same maths as Renew / Add sale.
 * Used by Add payment, Edit payment, Collect dues (panel + full page).
 * Call window.shgInitPaymentSaleForm(formOrRoot) after load or panel inject.
 */
(function (global) {
  function money(el) {
    if (!el) return 0;
    var n = parseFloat(el.value);
    return isNaN(n) ? 0 : n;
  }
  function rupee(n) {
    var v = Math.round(n * 100) / 100;
    return '₹' + v.toFixed(2);
  }
  function round2(n) {
    return Math.round(n * 100) / 100;
  }
  function paidLabel(n) {
    // Match renew/add-sale Amount Paid row (no currency prefix).
    return String(n % 1 === 0 ? n.toFixed(0) : n.toFixed(2));
  }

  function readModeExtras(form) {
    var node = form.querySelector('#payment-mode-extras') || document.getElementById('payment-mode-extras');
    if (!node) return {};
    try {
      return JSON.parse(node.textContent || '{}');
    } catch (e) {
      return {};
    }
  }

  function findForm(root) {
    if (root && root.tagName === 'FORM' && root.id === 'payment-sale-form') return root;
    if (root && root.querySelector) {
      var nested = root.querySelector('#payment-sale-form');
      if (nested) return nested;
    }
    return document.getElementById('payment-sale-form');
  }

  function initPaymentSaleForm(root) {
    var form = findForm(root);
    if (!form) return null;
    // Allow re-bind after panel re-inject (clear prior flag on new DOM nodes).
    if (form.getAttribute('data-shg-sale-bound') === '1') return form;
    form.setAttribute('data-shg-sale-bound', '1');

    var MODE_EXTRAS = readModeExtras(form);
    var CAN_SPLIT = form.getAttribute('data-can-split') === '1';
    var COLLECT_DUES = form.getAttribute('data-collect-dues') === '1';
    var DUES_MAX = parseFloat(form.getAttribute('data-dues-max') || '0') || 0;
    var methodInput = form.querySelector('#id_payment_method');
    var discountEl =
      form.querySelector('#id_discount_amount') ||
      form.querySelector('[name="discount_amount"]');
    var reverseEl = form.querySelector('#saleReverse');
    var billEl = form.querySelector('#saleBillAmount');
    var collectPaidEl = form.querySelector('#saleCollectPaid');
    var surchargeEl = form.querySelector('#saleSurchargePct');
    var surchargeAmountEl = form.querySelector('#id_surcharge_amount');
    var paidEl = form.querySelector('#id_amount');
    var remEl = form.querySelector('#id_rem_amount');
    var applyTaxEl = form.querySelector('#id_apply_taxes');
    var taxRateEl = form.querySelector('#saleTaxRate');
    var fillingDiscount = false;
    var lastPayable = 0;

    function paidFromModes() {
      var sum = 0;
      form.querySelectorAll('.js-mode-amount').forEach(function (el) {
        sum += money(el);
      });
      return round2(sum);
    }

    function refreshSale() {
      var list = Math.max(0, money(billEl));
      if (COLLECT_DUES && DUES_MAX > 0) list = Math.min(list, DUES_MAX);
      var applyTax = !COLLECT_DUES && !!(applyTaxEl && applyTaxEl.checked);
      var taxRate = applyTax ? parseFloat(taxRateEl && taxRateEl.value ? taxRateEl.value : '0') || 0 : 0;
      var reverse = COLLECT_DUES ? 0 : Math.max(0, money(reverseEl));
      var surchargePct = COLLECT_DUES ? 0 : Math.max(0, money(surchargeEl));
      var discount = 0;
      var base = 0;
      // Same reverse/discount path as renew / add sale.
      if (reverse > 0) {
        discount = Math.max(0, round2(list - reverse));
        if (discountEl) {
          fillingDiscount = true;
          discountEl.value = discount.toFixed(2);
          fillingDiscount = false;
        }
        base = reverse;
      } else {
        discount = COLLECT_DUES ? 0 : Math.max(0, money(discountEl));
        if (discount > list && list >= 0) {
          discount = 0;
          if (discountEl) discountEl.value = '0';
        }
        base = round2(list - discount);
      }
      var payable = round2(base * (1 + surchargePct / 100));
      var taxRaw = 0;
      if (applyTax && taxRate > 0 && payable > 0) {
        taxRaw = payable - payable / (1 + taxRate / 100);
      }
      var cgst = applyTax ? Number((taxRaw / 2).toFixed(2)) : 0;
      var sgst = applyTax ? Number((taxRaw / 2).toFixed(2)) : 0;
      var taxTotal = round2(cgst + sgst);
      var halfLabel = applyTax ? taxRate / 2 : 0;
      var paid = paidFromModes();
      if (paid <= 0 && collectPaidEl) paid = Math.max(0, money(collectPaidEl));
      if (COLLECT_DUES && DUES_MAX > 0 && paid > DUES_MAX) paid = DUES_MAX;
      if (collectPaidEl && document.activeElement !== collectPaidEl) {
        collectPaidEl.value = paid > 0 ? paid.toFixed(2) : '';
      }
      if (paidEl) paidEl.value = paid.toFixed(2);
      if (surchargeAmountEl) surchargeAmountEl.value = Math.max(0, round2(payable - base)).toFixed(2);
      lastPayable = payable;
      var remaining = COLLECT_DUES
        ? Math.max(0, round2((DUES_MAX || payable) - paid))
        : Math.max(0, round2(payable - paid));
      if (remEl) remEl.value = COLLECT_DUES ? '0.00' : remaining.toFixed(2);

      var payableLabel = form.querySelector('#salePayable');
      if (payableLabel) payableLabel.textContent = rupee(payable);
      var cgstEl = form.querySelector('#saleCgst');
      if (cgstEl) cgstEl.textContent = rupee(cgst);
      var sgstEl = form.querySelector('#saleSgst');
      if (sgstEl) sgstEl.textContent = rupee(sgst);
      var taxTotalEl = form.querySelector('#saleTaxTotal');
      if (taxTotalEl) taxTotalEl.textContent = rupee(taxTotal);
      var cgstRateEl = form.querySelector('#saleCgstRate');
      if (cgstRateEl) cgstRateEl.textContent = String(halfLabel);
      var sgstRateEl = form.querySelector('#saleSgstRate');
      if (sgstRateEl) sgstRateEl.textContent = String(halfLabel);
      var paidLbl = form.querySelector('#salePaid');
      if (paidLbl) paidLbl.textContent = paidLabel(paid);
      var remLabel = form.querySelector('#saleRemaining');
      if (remLabel) remLabel.textContent = rupee(remaining);
      var dueWrap = form.querySelector('#saleDueWrap');
      if (dueWrap) dueWrap.hidden = COLLECT_DUES || remaining <= 0;
      var couponRow = form.querySelector('#saleCouponRow');
      if (couponRow) couponRow.hidden = reverse > 0;
      var grand = form.querySelector('#saleGrand');
      if (grand) grand.textContent = '₹' + paidLabel(paid);
      var taxInc = form.querySelector('#saleTaxInc');
      if (taxInc) taxInc.hidden = !applyTax;
      if (taxRateEl) taxRateEl.disabled = !applyTax;
      syncSubmit(COLLECT_DUES ? paid : list, COLLECT_DUES ? 0 : remaining);
      if (typeof global.shgSyncRemDueDate === 'function') {
        global.shgSyncRemDueDate(remEl, form);
      }
    }

    function dueDateValid() {
      var el = form.querySelector('#id_rem_amount_due_date');
      if (!el) return false;
      var v = (el.value || '').trim();
      if (!v) return false;
      var parsed = new Date(
        v.length === 10 && v.charAt(2) === '-'
          ? v.slice(6) + '-' + v.slice(3, 5) + '-' + v.slice(0, 2)
          : v
      );
      return !isNaN(parsed.getTime());
    }

    function syncSubmit(list, remaining) {
      var btn = form.querySelector('#saleSubmit');
      if (!btn) return;
      var noBill = !(list > 0);
      var needsDate = remaining > 0 && !dueDateValid();
      var blocked = noBill || needsDate;
      btn.disabled = blocked;
      btn.classList.toggle('is-waiting', blocked);
      if (noBill) btn.title = COLLECT_DUES ? 'Enter the amount collecting first' : 'Enter the bill amount first';
      else if (needsDate) btn.title = 'Set the remaining amount due date';
      else btn.title = '';
    }

    function selectedModes() {
      return Array.prototype.slice.call(form.querySelectorAll('.js-pay-mode:checked')).map(function (el) {
        return { value: el.value, label: el.getAttribute('data-label') || el.value };
      });
    }

    function syncModeExtras(modes) {
      var need = {};
      modes.forEach(function (m) {
        (MODE_EXTRAS[m.value] || []).forEach(function (name) {
          need[name] = true;
        });
      });
      ['transaction_id', 'bank_name', 'cheque_number', 'approve_code', 'card_type', 'upi_or_ref'].forEach(
        function (name) {
          var el = form.querySelector('[data-field="' + name + '"]');
          if (!el) return;
          var show = !!need[name];
          el.style.display = show ? '' : 'none';
          if (!show) {
            el.querySelectorAll('input, select, textarea').forEach(function (inp) {
              inp.value = '';
            });
          }
        }
      );
    }

    function renderModeAmounts() {
      var box = form.querySelector('#saleModeAmounts');
      var countEl = form.querySelector('#shgSplitCount');
      var modes = selectedModes();
      if (!box) return modes;
      var prevAmount = {};
      var prevRef = {};
      box.querySelectorAll('.js-mode-amount').forEach(function (inp) {
        prevAmount[inp.getAttribute('data-method')] = inp.value;
      });
      box.querySelectorAll('.js-mode-ref').forEach(function (inp) {
        prevRef[inp.getAttribute('data-method')] = inp.value;
      });
      var multi = CAN_SPLIT && modes.length >= 2;
      var html = '';
      modes.forEach(function (m, i) {
        var amountAttrs = multi ? ' name="split-' + i + '-amount"' : '';
        var methodHidden = multi
          ? '<input type="hidden" name="split-' + i + '-method" value="' + m.value + '">'
          : '';
        var ref = multi
          ? '<input class="form-control js-mode-ref mt-2" data-method="' +
            m.value +
            '" name="split-' +
            i +
            '-ref" type="text" placeholder="Reference" value="' +
            (prevRef[m.value] || '') +
            '">'
          : '';
        html +=
          '<div class="mt-3"><div class="fw-semibold mb-1">' +
          m.label +
          '</div>' +
          '<input class="form-control js-mode-amount" placeholder="Amount" inputmode="decimal" data-method="' +
          m.value +
          '"' +
          amountAttrs +
          ' type="number" min="0" step="0.01" value="' +
          (prevAmount[m.value] || '') +
          '">' +
          methodHidden +
          ref +
          '</div>';
      });
      box.innerHTML = html;
      if (countEl) countEl.value = multi ? String(modes.length) : '0';
      box.querySelectorAll('.js-mode-amount').forEach(function (inp) {
        inp.addEventListener('input', function () {
          onModeAmount(inp);
        });
      });
      return modes;
    }

    function onModeAmount(inp) {
      var sum = 0;
      form.querySelectorAll('.js-mode-amount').forEach(function (el) {
        sum += money(el);
      });
      if (lastPayable > 0 && sum - lastPayable > 0.009) {
        inp.value = '';
        window.alert('Amount exceeds payable amount');
      }
      refreshSale();
    }

    function syncPayModes() {
      var modes = selectedModes();
      if (!modes.length) {
        var seedMethod = (form.getAttribute('data-seed-method') || 'OTHER').trim() || 'OTHER';
        var seedBox =
          form.querySelector('#mode_' + seedMethod) ||
          form.querySelector('#mode_OTHER') ||
          form.querySelector('.js-pay-mode');
        if (seedBox) {
          seedBox.checked = true;
          modes = selectedModes();
        }
      }
      if (!CAN_SPLIT && modes.length > 1) {
        var keep = modes[modes.length - 1];
        form.querySelectorAll('.js-pay-mode').forEach(function (el) {
          el.checked = el.value === keep.value;
        });
        modes = selectedModes();
      }
      if (methodInput) methodInput.value = modes[0] ? modes[0].value : 'OTHER';
      modes = renderModeAmounts();
      syncModeExtras(modes);
      if (typeof global.shgInitPaymentExtras === 'function') {
        global.shgInitPaymentExtras({ root: form, methodEl: methodInput, remEl: remEl });
      }
      refreshSale();
    }

    form.querySelectorAll('.js-pay-mode').forEach(function (el) {
      el.addEventListener('change', function () {
        if (!CAN_SPLIT && el.checked) {
          form.querySelectorAll('.js-pay-mode:checked').forEach(function (other) {
            if (other !== el) other.checked = false;
          });
        }
        syncPayModes();
      });
    });
    if (billEl) billEl.addEventListener('input', refreshSale);
    if (collectPaidEl) {
      collectPaidEl.addEventListener('input', function () {
        var v = Math.max(0, money(collectPaidEl));
        if (COLLECT_DUES && DUES_MAX > 0 && v > DUES_MAX) {
          v = DUES_MAX;
          collectPaidEl.value = v.toFixed(2);
        }
        var first = form.querySelector('.js-mode-amount');
        if (first && selectedModes().length <= 1) first.value = v ? v.toFixed(2) : '';
        if (paidEl) paidEl.value = v.toFixed(2);
        refreshSale();
      });
    }
    if (discountEl) {
      discountEl.addEventListener('input', function () {
        if (fillingDiscount) return;
        if (reverseEl && money(reverseEl) > 0) reverseEl.value = '0';
        refreshSale();
      });
    }
    if (reverseEl) reverseEl.addEventListener('input', refreshSale);
    if (surchargeEl) surchargeEl.addEventListener('input', refreshSale);
    if (taxRateEl) taxRateEl.addEventListener('change', refreshSale);
    if (applyTaxEl) applyTaxEl.addEventListener('change', refreshSale);
    var dueDateEl = form.querySelector('#id_rem_amount_due_date');
    if (dueDateEl) {
      dueDateEl.addEventListener('input', refreshSale);
      dueDateEl.addEventListener('change', refreshSale);
    }
    form.addEventListener('submit', function (ev) {
      refreshSale();
      var btn = form.querySelector('#saleSubmit');
      if (btn && btn.disabled) ev.preventDefault();
    });

    // --- Seeds (edit payment / collect dues) — same calculator as renew ---
    var seedDisc = form.getAttribute('data-seed-discount');
    if (discountEl && seedDisc !== null && seedDisc !== '' && !discountEl.value) {
      discountEl.value = seedDisc;
    }
    if (reverseEl && (reverseEl.value === '' || reverseEl.value === null)) {
      reverseEl.value = '0';
    }
    if (surchargeEl && (surchargeEl.value === '' || surchargeEl.value === null)) {
      surchargeEl.value = '0';
    }
    var seedTax = form.getAttribute('data-seed-tax-rate');
    if (taxRateEl && seedTax) {
      var match = Array.prototype.find.call(taxRateEl.options, function (opt) {
        return Math.abs(parseFloat(opt.value) - parseFloat(seedTax)) < 0.05;
      });
      if (match) taxRateEl.value = match.value;
      else {
        var opt = document.createElement('option');
        opt.value = String(seedTax);
        opt.textContent = seedTax + '%';
        taxRateEl.appendChild(opt);
        taxRateEl.value = String(seedTax);
      }
    }

    var seedNode = form.querySelector('#payment-split-seed');
    var splits = [];
    try {
      splits = seedNode ? JSON.parse(seedNode.textContent || '[]') : [];
    } catch (e) {
      splits = [];
    }
    if (CAN_SPLIT && splits.length >= 2) {
      form.querySelectorAll('.js-pay-mode').forEach(function (el) {
        el.checked = false;
      });
      splits.forEach(function (row) {
        var box = form.querySelector('#mode_' + row.method);
        if (box) box.checked = true;
      });
    }
    var seedSur = parseFloat(form.getAttribute('data-seed-surcharge') || '0') || 0;
    if (seedSur > 0 && surchargeEl && billEl) {
      var surBase = Math.max(0, money(billEl) - money(discountEl));
      if (surBase > 0) surchargeEl.value = ((seedSur / surBase) * 100).toFixed(2);
    }
    syncPayModes();
    if (CAN_SPLIT && splits.length >= 2) {
      splits.forEach(function (row) {
        var inp = form.querySelector('.js-mode-amount[data-method="' + row.method + '"]');
        if (inp) inp.value = row.amount;
      });
    } else {
      var seedPaid = form.getAttribute('data-seed-paid') || '';
      var firstAmt = form.querySelector('.js-mode-amount');
      if (firstAmt && seedPaid) firstAmt.value = seedPaid;
    }
    refreshSale();
    form._shgRefreshSale = refreshSale;
    return form;
  }

  global.shgInitPaymentSaleForm = initPaymentSaleForm;
  global.shgRefreshPaymentSale = function (root) {
    var form = findForm(root);
    if (form && typeof form._shgRefreshSale === 'function') form._shgRefreshSale();
  };
})(window);
