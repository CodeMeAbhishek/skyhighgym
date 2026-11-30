# Screen 36 — Multi-plan invoice / sale cart — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG local |
| Explored | 2026-11-27 |
| Side | **SHG only** |
| Paths | `/members/add/` wizard; `/members/<pk>/renew/`; invoice `/members/<pk>/payment/<id>/invoice/` |
| Evidence | Live UI + code: `member_create.py`, `renew_member`, `_build_invoice_context`, `_invoice_document.html`, `PaymentHistory` |

## Admission wizard (`/members/add/`)

| Step | Multi-plan relevant controls |
|------|------------------------------|
| 2 Plan | Program radio **GP / PP** · package category filter · one primary `package` · optional **Add Personal Programme (PP)** (`add_pp`) · PP package/dates · Trainer |
| 3 Payment | Primary amount/rem + twin PP amount fields · Apply Taxes · Generate invoice · one tender block |

**Behaviour today:** `create_member_from_cleaned_data` creates **one membership + one `PaymentHistory` per program**. When GP + `add_pp`, **two** payments each call `next_invoice_number()` → **two Bill Nos**.

## Renew / Resale (`/members/<pk>/renew/`, resale)

| Control | Today |
|---------|-------|
| Program | GP **or** PP (radio) |
| Optional | `add_pp` while renewing GP → second membership + **second** payment / invoice # |
| Package | Category-labelled `MembershipPackage` |

## Invoice face

| Element | Today |
|---------|-------|
| Template | `_invoice_document.html` |
| Plan / particulars table | **Single** row: `#` · Particulars (+ program) · SAC · Rate · Amount |
| Period | From `payment.period` only |
| Bill No | `payment.invoice_number` (`SHGF/FY/N`) unique per `PaymentHistory` |
| Payment log / totals / T&Cs | Present (screens 28–33) |
| Comments | Hook/remarks area — **Track 2 owns Comments UI** (do not claim) |

## Data model (current)

| Model | Role |
|-------|------|
| `PaymentHistory` | One amount, tax, discount, `invoice_number` (partial unique), optional FK `period` → one `MemberMembership` |
| `MemberMembership` | One package / program / dates |
| No invoice line table | Multi-plan = multiple payments |

## Gap vs product goal (SHG inventory only)

| Gap | Observation |
|-----|-------------|
| G1 | No true cart of N plans → **one** Bill No |
| G2 | Invoice face cannot show N plan rows (duration / start–end / program) |
| G3 | `_build_invoice_context` builds one particulars string from single period |
| G4 | Unique `invoice_number` on `PaymentHistory` blocks “same number on many payments” without schema change |

## Explicit non-goals (other tracks)

- Trial slot calendar (Track 3)
- Free-text Comments block UI (Track 2)
