# Screen 37 — Invoice Comments + plan columns (Duration / Sessions / ID / Plan Name / Start Date / End Date)

| Field | Value |
|-------|-------|
| GymOWl | `/payment/invoice-detail?id=1505884` |
| SHG | `/members/<pk>/payment/<payment_pk>/invoice/` |
| Explored | 2026-11-27 |
| Status | Track 2 + **C06** + **Plan Name / Start Date labels** implemented + re-verified 2026-11-27 |

**Side inventories (do not mix):**

- GymOWl only: [`37_invoice_comments_plan_cols_GYMOWL_ONLY.md`](37_invoice_comments_plan_cols_GYMOWL_ONLY.md)
- SHG only: [`37_invoice_comments_plan_cols_SHG_ONLY.md`](37_invoice_comments_plan_cols_SHG_ONLY.md)

## Gap matrix

| ID | Capability | GymOWl | SHG (pre) | Decision |
|----|------------|--------|-----------|----------|
| C01 | Comments free text below totals / above T&Cs | Yes (`AXIS QR`) | Remarks = amount only | **closed** — reuse `PaymentHistory.notes`; Comments on face |
| C02 | Persist comments from admission / renew / payment | Yes (sale flow) | Renew + payment have Notes; admission stamps system note | **closed** — Comments on wizard/legacy admission + renew/payment |
| C03 | Plan row Duration | Yes (`3 Months`) | Computed `duration_label` unused on table | **closed** — Duration column via `invoice_lines` |
| C04 | Plan row Sessions | Yes (`75`) | Package `session_limit` unused on invoice | **closed** — Sessions column when any row has a limit |
| C05 | Multi-plan cart line items | Yes (cart) | Single particulars row | **out of scope** — Track 1; template loops `invoice_lines` |
| C06 | Full GymOWl plan headers (ID / Start / End as cols) | Yes (`ID` · Start Date · End Date) | Duration/Sessions/Start/End; **no ID col** | **closed** — **ID** = period pk → package pk; Start/End always shown |
| C07 | Plan Name column + Start Date / End Date labels | Yes (`Plan Name` · `Start Date` · `End Date`) | Name embedded in Particulars; headers `Start` / `End` | **closed** — Plan Name col; Particulars = Reg only; Start Date / End Date |

## Files allowed

- `members/templates/members/_invoice_document.html`
- `members/templates/members/invoice_email.html` (styles)
- `static/shg_invoice.css`
- `members/views.py` — `_build_invoice_context` (+ admission wire if needed)
- `members/forms.py` — Comments labels / admission field
- `members/templates/members/member_form.html` — Comments control
- `members/utils/member_create.py` — persist comments → `PaymentHistory.notes`
- `members/utils/invoice_lines.py` — plan row context (`plan_id`, `plan_name`, dates)
- Parity notes under `docs/audit/10_SCREEN_PARITY/37_*`

## Out of scope

- Multi-plan cart / multi membership (Track 1)
- Trial calendar (Track 3)
- Dropping Particulars / SAC / Rate (SHG tax-invoice extras)
- Commits

## Post-implement verification

| Check | GymOWl (`1505884`) | SHG | Result |
|-------|--------------------|-----|--------|
| Comments heading + free text | Comments · `AXIS QR` | Comments · `AXIS QR` (`/members/29/payment/2/invoice/`) | **closed** |
| Placement | Below totals / above T&Cs | Same order in DOM | **closed** |
| Duration on plan row | `3 Months` | `1 Month` (package / period) | **closed** |
| Sessions on plan row | `75` | Shown when `package.session_limit` set; hidden when all rows `—` | **closed** |
| **ID** column | `1414033` | Multi `39`/`40` (`/members/35/payment/18/invoice/`); single `27` (`…/29/…/2/…`) | **closed** |
| **Plan Name** | `GYM WORKOUT` | Multi package names; Particulars = `Reg. No - …` only | **closed** |
| **Start Date** / **End Date** | `27-11-2026` · `26-02-27` | Multi `27-11-2026` · `27-12-26`; single `23-11-2026` · `23-12-26` | **closed** — those SHG samples were captured before 2026-12-12, when a new end date became one day before the same date next period (`docs/MEMBERSHIP_END_DATE.md`). A 3-month plan starting 27-11-2026 now ends 26-02-2027, matching GymOWl. |
| Multi-line loop | Multi cart schema | 2 `PaymentInvoiceLine` rows on payment 18 | **closed** |
| Headers (SHG) | ID · Plan Name · Duration · Sessions · Start Date · End Date · Plan Amount | `#` · **ID** · **Plan Name** · Particulars · Duration · (Sessions*) · **Start Date** · **End Date** · SAC/HSN · Rate · Amount | **closed** |

Re-opened GymOWl invoice-detail (CDP table scrape) + SHG combo/single invoice faces after C07. No commits. No cookies/PII in docs.
