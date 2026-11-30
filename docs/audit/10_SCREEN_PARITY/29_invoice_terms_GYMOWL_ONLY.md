# Screen 29 — Invoice Terms & Conditions / template size — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Paths | `/configurations`; invoice `/payment/invoice-detail?id=…` |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Evidence | Live UI (read-only; no Submit). No save. |

## Configuration (`/configurations`)

| Control | Observed |
|---------|----------|
| Scope radios | **All** / General Training / Personal Training (`term_type` 1/2/3) |
| **Term & Conditions** | Large textarea; HTML with `<br>` line breaks; placeholder “Type your text here…” |
| Live All content | Starts `RULES AND CONDITIONS` then numbered 1–16 + Note about physician (~2471 chars) |
| **Template Size** | Custom dropdown: **A4** (selected), **A5**, **Double A5** |
| Attendance Followup | Number (7) — adjacent, not invoice T&Cs |
| Submit | Present — **not clicked** |

## Invoice face (T&Cs block)

| Element | Observed |
|---------|----------|
| Heading | **Terms & conditions** (h5-weight) |
| Body | Full RULES AND CONDITIONS 1–16 + Note; ~14px, dense, full invoice width |
| Footer row | **Authorized by:** gym name (left) · **Member signature:** dotted line (right) |
| Placement | Below Comments / totals; before page end |

## Explicit non-goals

- No Submit on Configuration; no Edit gym; no Delete payment.
