# Payment system cross-audit — 2026-12-07

Scope: create / edit / delete / invoice / reports / selection helpers after recent upgrade & invoice fixes.

## Already fixed (verified in code)

| Area | Fix |
|------|-----|
| Membership Invoice CTA | `latest_sale_payment_for_period` — newest sale/upgrade; skips refund, balance, freeze, transfer |
| Edit membership payment | Same helper (form + save) |
| ID card fees/receipt | Same helper |
| Invoice list price after upgrade | Prefer `PaymentInvoiceLine.package` rack |
| Historical lineless open | `ensure_single_line` skips when newer sale exists |
| Freeze / transfer face | Fee line specs |
| PP renew same-day | Always create new payment + lines |
| Upgrade as fake balance | Sibling heuristic only for `GYM`/`PP` |
| Upgrade UI | `shg-sale` shell + payment extras / splits |
| Auto Comment / Remark | `client_notes` friendly stamps + humanize on reprint |

Local DB spot-check: **0** sale/upgrade rows missing invoice lines; **0** line.period ≠ payment.period mismatches.

---

## CRITICAL / MEDIUM — fixed 2026-12-08

| # | Issue | Fix |
|---|--------|-----|
| 1 | Payment edit same-date merge/delete | Removed; always updates targeted pk |
| 2 | Profile/member create path rewrote GYM payment ≤7d | Removed payment create/update from that form path |
| 3 | Add Payment no invoice lines | Stamps `create_invoice_lines` when `period` set (rack when available) |
| 4 | Transfer left line.period stale | Bulk-updates `PaymentInvoiceLine.period_id` with moved payments |
| 5 | Due report included TRANSFER / balance | Same filter as `latest_sale_payment_for_period` |
| 6 | PT sales first invoice no. | Prefers latest sale/upgrade invoice; skips `clears_payment` |
| 7 | Excel Renewals/PP oldest GYM/PP | Uses `latest_sale_payment_for_period` |
| 8 | Upgrade line amount = cash paid | Line amount = `package_list_price`; paid stays on payment row |
| 9 | Refund left original rem | Reduces original rem by refund (capped); syncs door access when fully refunded |
| 10 | Merge skipped clears_payment | Obsolete with #1 |

Tests: `members/tests/test_payment_audit_fixes.py` + upgrade line assertion in `test_upgrade_sale_ui`.

---

## LOW / data / intentional

| Item | Notes |
|------|--------|
| 58 zero/null amount sale rows | Mostly legacy/import; watch desk ₹0 upgrades with typed pay |
| Add-on membership note lines | Still technical in DB; UI Remark hides them (OK) |
| `get_payment_for_renewal` / unused helpers | Dead; delete or harden if reused |
| Invoice header `start_date`/`end_date` from live period | Unused when lines exist (OK) |
| Balance receipts printable from Payments tab | Kebab excludes them; opening by pk uses balance face logic (OK if intentional) |
| Collect-dues `generate_invoice` | Currently no bal invoice numbers in local DB (OK) |

---

## Healthy

- New member / renew GP / upgrade / freeze / transfer create paths stamp invoice lines
- Sale notify email/WhatsApp PDF uses the payment just created
- Payments list / profile Payments Invoice uses row `payment_pk`
- Coupon strip without `PaymentHistory.discount` permission
- Rem due-date required when rem > 0 on sale forms
- Split payment parse/save on renew / upgrade / add / edit (when permitted)
- Invoice balance modes `issued` vs `current`
- Door access sync after sale / dues (separate from money face)

---

## Post-implement verification

- [x] #1–#9 closed in code (see table above)
- Re-run: `test_payment_audit_fixes`, `test_upgrade_sale_ui`, `test_payment_tags`, `test_invoice_printing`, `test_collect_dues`, `test_client_notes`
