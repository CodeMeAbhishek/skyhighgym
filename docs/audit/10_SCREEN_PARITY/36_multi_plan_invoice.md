# Screen 36 — Multi-plan invoice (true F13)

| Field | Value |
|-------|-------|
| GymOWl | Fresh Sale multi-tab cart; invoice plan table |
| SHG | Admission wizard + renew/resale; `_invoice_document.html` |
| Explored | 2026-11-27 |
| Status | **Implemented** — E2E verified |

**Side inventories:**

- GymOWl only: [`36_multi_plan_invoice_GYMOWL_ONLY.md`](36_multi_plan_invoice_GYMOWL_ONLY.md)
- SHG only: [`36_multi_plan_invoice_SHG_ONLY.md`](36_multi_plan_invoice_SHG_ONLY.md)

---

## Feature matrix

| ID | Feature | GymOWl | SHG before | Decision | Result |
|----|---------|--------|------------|----------|--------|
| M01 | Select GT + PT (N categories) in one sale | Tabs + `gt_plan_id`/`pt_plan_id`; total sums | GP + optional `add_pp` (two payments) | implement shared invoice | **closed** |
| M02 | One Bill No for multi-plan sale | One payment / Bill No | Two `invoice_number`s | implement | **closed** |
| M03 | Invoice face N plan rows | ID · Plan · Duration · Sessions · Start · End · Amount | Single particulars row | implement | **closed** (Particulars · Duration · Sessions* · Start · End · Amount) |
| M04 | Single-plan path unchanged | 1 line | 1 payment | keep + 1 line | **closed** |
| M05 | Discount + GST inclusive math | Selected Plans Total / Discount / CGST+SGST on payment | Existing on `PaymentHistory` | keep; stamp on parent payment | **closed** |
| M06 | Comments on invoice | Free text | Track 2 | **defer** (hook only) | deferred |
| M07 | Trial slot calendar | — | — | Track 3 | out of scope |

---

## Model design (chosen)

**`PaymentInvoiceLine`** child of `PaymentHistory` (not shared `invoice_number` across payments — unique constraint stays).

| Field | Purpose |
|-------|---------|
| `payment` | Parent sale / invoice |
| `period` | `MemberMembership` this line covers (nullable for legacy) |
| `package` | Source package (nullable) |
| `line_no` | Display order |
| `plan_name` | e.g. GYM WORKOUT |
| `program_type` / `program_label` | GP / PP |
| `duration_label` | e.g. 1 Month |
| `sessions` | Optional session cap |
| `start_date` / `end_date` | Period |
| `amount` | Line charged amount (GST-inclusive when taxes applied) |

**Sale write path:** create N memberships → **one** `PaymentHistory` (amount = sum of line amounts; rem/discount/tax on parent; one `allocate_invoice_number`) → N `PaymentInvoiceLine` rows. `payment.period` = primary (first) membership for backward-compatible links.

**Legacy invoices:** `_build_invoice_context` synthesizes one line from `payment.period` when no `invoice_lines` exist.

---

## Ownership vs other tracks

| Area | Owner |
|------|-------|
| Plan LINE ROWS table on invoice face | **Track 1 (this)** |
| Comments section below totals | **Track 2** |
| Trial slot calendar | **Track 3** |

---

## Files changed

- `members/models.py` — `PaymentInvoiceLine`
- `members/migrations/0048_payment_invoice_line.py`
- `members/utils/invoice_lines.py` — create/serialize helpers
- `members/utils/member_create.py` — one payment + N lines for GP / PP / GP+PP
- `members/views.py` — renew merge + line stamp; upgrade one-line; `_build_invoice_context` loads lines
- `members/templates/members/_invoice_document.html` — multi-row plan table + Start/End
- `members/templates/members/member_registration_wizard.html` — cart notice on payment step
- `members/forms.py` — `add_pp` help text
- `members/tests/test_multi_plan_invoice.py`
- Parity notes `36_multi_plan_invoice*.md`

## Post-implement verification (2026-11-27)

| Path | Result |
|------|--------|
| New member GP only | Member 33 / pay 16 / `SHGF/2026-27/1` — **1 line**; face OK |
| New member PP only | Member 34 / pay 17 / `SHGF/2026-27/2` — **1 line** |
| New member GP+PP | Member 35 / pay 18 / `SHGF/2026-27/3` — **1 bill, 2 lines** (₹1500+₹5000=₹6500); both memberships active |
| Renew single GP | Member 33 / pay 19 / `SHGF/2026-27/4` — **1 line** |
| Upgrade / resale | Upgrade stamps **1 line** on save; face synthesizes line for legacy if missing |
| Unit tests | `test_multi_plan_invoice` + `PackageCreateMemberTests` green |

### Deferred

- Exact GymOWl 5-tab simultaneous radios for Complete/Group/Transformation (SHG uses package category + GP/`add_pp` PP cart).
- Comments UI (Track 2).
- Browser click-through of full wizard UI for combo (exercised via `create_member_from_cleaned_data` + live invoice face).
