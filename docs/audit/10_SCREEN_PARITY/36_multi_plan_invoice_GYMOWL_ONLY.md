# Screen 36 — Multi-plan invoice / sale cart — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Safety | READ ONLY — Fresh Sale plan radios selected for totals only; **no Submit / save / delete / SMS / email** |
| Evidence | Live UI Cursor browser: Fresh Sale `member_id=842372`; invoice face `id=1505884`; payments list. Prior DTO notes (`gt_plan_id` / `pt_plan_id`). |

## Entry

| Surface | Path / control |
|---------|----------------|
| Fresh Sale (Add to New Sale) | `/members/profile/sale/fresh?member_id={id}` from Memberships chrome **Add to New Sale** |
| Renew Plan | `/members/profile/sale/renewsale` (shared sale shell; same plan tabs — prior screen 15/19) |
| Resale / Upgrade | Shared category tabs + Selected Plans Total (screens 18/19) |
| Invoice face | `/payment/invoice-detail?id={paymentId}` |

## Fresh Sale — multi-category plan cart (exercised)

**Title:** Fresh Sale  

**Category tabs (one radio group per tab):**

| Tab | Radio name (DOM) | Sample plans (Name / Duration / Cost) |
|-----|------------------|----------------------------------------|
| General Training | `gt_plan_id` | GYM WORKOUT 1M ₹3000 · 3M ₹7000 · 6M ₹11000 · 12M ₹18000 |
| Personal Training | `pt_plan_id` | Personal Training 1M ₹9000 · 3M ₹25000 · 2M ₹18000 |
| Complete Fitness | (tab present; empty table this gym) | — |
| Group EX | (tab present; empty) | — |
| Transformation | (tab present; empty) | — |

**Per-plan row columns:** Name · Duration · Trainer (select) · Cost · Start Date  

**Clear Selected** clears chosen plan radios across tabs.

### Multi-select behaviour (read-only proof)

| Step | Result |
|------|--------|
| Select GT `gt_plan_id=15619` (1 Month ₹3000) | **Selected Plans Total** → ₹3000.00 |
| Keep GT; switch to PT; select `pt_plan_id=15717` (1 Month ₹9000) | Both radios remain checked; **Selected Plans Total** → **₹12000.00**; **Payable Amount** → ₹12000.00 |

Inference: one sale submit can carry **N category plan ids** (`gt_plan_id` + `pt_plan_id` + …) into **one payment / one Bill No**, with cart total = sum of selected plan costs (before discount/tax).

DTO keys (prior REA / catalog, aligned with live radio `name`s): `gt_plan_id`, `pt_plan_id`, `fitness_plan_id`, `trans_plan_id`, plus shared money fields (`final_discount`, `is_tax`, `paid_amount`, …).

## Payment / totals strip (same sale shell)

| Control | Notes |
|---------|-------|
| Comment | Free-text (Track 2 owns Comments on invoice face — not this track) |
| Tender | Online / Wallet / Cheque / Cash / Other |
| Selected Plans Total | Sum of selected category plans |
| Total Discount · Subtotal · Surcharges | Editable |
| Coupon Code + Apply | Present |
| Apply Taxes* | Select Tax → CGST / SGST / Total Taxes |
| Amount Paid · Remaining Amount · Remaining Due Date | Present |
| Generate invoice checkbox | “I want to make payment and generate invoice” |
| Submit | Amount CTA (not exercised) |

## Invoice face — plan table (structure)

Sample single-plan renew (`/payment/invoice-detail?id=1505884`, Bill No `SHGF/2026-27/300`):

| Columns | Sample row |
|---------|------------|
| ID · Plan Name · Duration · Sessions · Start Date · End Date · Plan Amount | `1414033` · GYM WORKOUT · 3 Months · 75 · 27-11-2026 · 26-02-27 · ₹7000.00 |

**Payment log** (one payment row under plan table): `#` · Invoice/Receipt No · Amount (ex-GST) · CGST · SGST · Amount Paid (Inclusive GST) · Payment Mode · Payment Date · Received by  

**Totals footer:** Selected Plans Total · Grand Total · Discount · Surcharge(%) · Paid Amount  

No historical **multi-row** plan table was opened this pass (recent payments list rows showed Plan Type **General Training** only). Face table schema clearly supports **N plan rows** under one Bill No; sale cart proves multi-category selection into one totals strip.

## Explicit non-goals this pass

- No Submit / invoice create / Change Invoice Date / Delete / email.
- Trial slot calendar and free-text Comments UI ownership left to other tracks.
- Upgrade/resale submit not exercised.
