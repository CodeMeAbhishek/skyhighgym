# Screen 33 — Tax Invoice face shell (Bill From/To + Payment log)

| Field | Value |
|-------|-------|
| GymOWl | `/payment/invoice-detail?id=1505884` |
| SHG | `/members/<pk>/payment/<payment_pk>/invoice/` |
| Explored | 2026-11-27 |
| Status | Track 1 implemented + re-verified 2026-11-27 |
| Superseded | Face, CSS and print fit: see `55_invoice_gymowl_a4_print.md` (2026-12-05) |

**Side inventories (do not mix):**

- GymOWl only: [`33_invoice_face_shell_GYMOWL_ONLY.md`](33_invoice_face_shell_GYMOWL_ONLY.md)
- SHG only: [`33_invoice_face_shell_SHG_ONLY.md`](33_invoice_face_shell_SHG_ONLY.md)

## Gap matrix

| ID | Capability | GymOWl | SHG (pre) | Decision |
|----|------------|--------|-----------|----------|
| F01 | Bill From: name → address → phone | Yes | GST/SAC/POS inside card; Phone labeled | **closed** — GST/SAC/POS in header meta; Bill From = name/address/phone |
| F02 | Bill To: name → Client ID → phone | Yes (`Client ID: --`) | Extra Payment/Program/Period; Client ID often missing | **closed** — Client ID `--` when empty; mode in payment log |
| F03 | Party label accent (Bill From/To) | Orange heading | Muted uppercase | **closed** — brand accent “Bill From/To” |
| F04 | Payment log grid | 9 cols incl. CGST/SGST | Absent (tax only in totals) | **closed** |
| F05 | Received by | Admin / staff | No PaymentHistory.created_by | **closed (partial data)** — AuditLog CREATE user if any, else gym short name (`SHG` on sample) |
| F06 | Discount + T&Cs + signatures | Yes | Yes | **closed** — kept |
| F07 | Plan table GymOWl columns | ID/Duration/Sessions/… | Particulars/SAC/Rate | **deferred** — out of Track 1 face-shell scope |
| F08 | Comments block | Yes | Remarks only | **deferred** |

## Files allowed

- `members/templates/members/_invoice_document.html`
- `members/templates/members/invoice.html`
- `members/templates/members/invoice_email.html`
- `static/shg_invoice.css`
- `members/views.py` — `_build_invoice_context` context fields only

## Out of scope

- Payments list date filters (Track 2)
- Biometric / device pages (Track 3)
- Commits

## Post-implement verification

| Check | GymOWl (`1505884`) | SHG (`/members/29/payment/2/invoice/`) | Result |
|-------|--------------------|----------------------------------------|--------|
| Bill From order | name → address → phone | name → address → phone | **closed** |
| Bill To order | name → Client ID → phone | name → Client ID (`--`) → phone | **closed** |
| Header GST/SAC/POS | Yes | Meta grid under brand | **closed** |
| Payment log columns | `#` · Invoice/Receipt · Amount · CGST · SGST · Amount Paid · Mode · Date · Received by | Same 9 headers | **closed** |
| Sample log math | 6666.66+166.67+166.67=7000 | 1271.19+114.41+114.40=1500 | **closed** |
| Discount / T&Cs / signatures | Present | Present (Discount ₹270; RULES; Authorized by) | **closed** |
| Received by staff | Admin | Fallback `SHG` (no CREATE audit user on sample) | **partial** — data gap, not UI |
| Plan table columns | GymOWl plan grid | SHG particulars table | **deferred** |
| Comments | AXIS QR | Remarks amount only | **deferred** |

Re-opened both faces read-only after implement. Track 2 (payments date filters) and Track 3 (biometric/device) not touched. No commits.
