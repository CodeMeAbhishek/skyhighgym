# Screen 11 — Due Membership (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/report/due-membership-report` |
| SHG coverage | `/members/reports/due-membership/` (+ Renewal / Dues / Balance Due) |
| Explored | 2026-11-27 |
| Status | **Implemented** — dedicated Due Membership Report + CSV/XLS export |

**Side inventories:**

- GymOWl: [`11_due_membership_GYMOWL_ONLY.md`](11_due_membership_GYMOWL_ONLY.md)
- SHG: [`11_due_membership_SHG_ONLY.md`](11_due_membership_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| DM01 | Memberships ending in date window | Yes (calendar range) | Yes — report date from/to + Renewal months | map + dedicated report | **covered** |
| DM02 | Reports nav + XLS/CSV export | Yes | Yes — Reports → Due Membership | implement | **closed** |
| DM03 | Without Resale / Exclude Upcoming | Yes | Both on Due Membership Report; Without Resale also on Renewal | implement | **closed** |
| DM04 | Trainer / price / discount / closed-by cols | Yes | Trainer + price + discount + status; **skip closed-by** (no SHG data) | implement available cols | **closed** (closed-by n/a) |
| DM05 | Payment “dues” | Separate Balance Due | Dues list + Balance Due report | already closed | **n/a** |

## Decision

Build a dedicated **Due Membership Report** under Reports (user request 2026-11-27). Renewal remains the operational card list; the report adds calendar window, Exclude Upcoming, richer columns, and export.

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| DM01 date window | **closed** | `/members/reports/due-membership/?from=&to=` |
| DM02 Reports + export | **closed** | Nav + CSV/XLS (`format=csv` / `xlsx`) |
| DM03 Without Resale | **closed** | Report checkbox + Renewal switch |
| DM03 Exclude Upcoming | **closed** | Report checkbox (`start_date ≤ today`) |
| DM04 columns | **closed** | Member, plan, start/end, trainer, price, discount, status; closed-by skipped |
| E2E | **PASS** | 2026-11-27 |

### E2E (local 2026-11-27)

| Step | Result | Detail |
|------|--------|--------|
| Open report | PASS | `http://127.0.0.1:8000/members/reports/due-membership/?from=2026-11-27&to=2026-12-31` |
| Rows appear | PASS | Member **33** `A5` Track1 GPOnly; **43** `RE2E1` Resale E2E Due (pre-filter) |
| Without Resale | PASS | `?without_resale=on` drops **43** / **46**; keeps **33** `A5` |
| CSV export | PASS | `format=csv` → `due_membership_2026-11-27_2026-12-31.csv`; contains `A5,Track1 GPOnly`; no `Resale E2E Due` |

**IDs used:** member **33** (`A5`), **43** (`RE2E1`), **46** (`RE2E2`).
