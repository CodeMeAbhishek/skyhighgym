# Screen 37 — Invoice Comments + plan columns — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl admin |
| Path | `/payment/invoice-detail?id=1505884` |
| Sample | Bill No `SHGF/2026-27/300` · Renew Payment · Subin R S |
| Explored | 2026-11-27 (re-open C07 Plan Name / date labels) |
| Side | **GymOWl only** |
| Evidence | Live UI + CDP table scrape (read-only). No save/edit/delete/SMS/email. |

## Plan table columns (L→R)

| Header | Sample cell |
|--------|-------------|
| **ID** | `1414033` |
| **Plan Name** | `GYM WORKOUT` |
| **Duration** | `3 Months` |
| **Sessions** | `75` |
| **Start Date** | `27-11-2026` |
| **End Date** | `26-02-27` |
| **Plan Amount** | `₹7000.00` |

Single plan row on this renew invoice. Headers and first data row confirmed via DOM `table[0]` (C07 pass).

## Comments + T&Cs (placement context for C01)

| Block | Observed |
|-------|----------|
| Comments | Heading **Comments** · body `AXIS QR` |
| Placement | Below paid-amount totals · above **Terms & conditions** |
| Terms | RULES AND CONDITIONS (long) |

## Explicit non-goals

- No multi-plan historical invoice opened this pass (schema supports N rows).
- No PDF / print / email actions.
- No SHG comparison in this file.
