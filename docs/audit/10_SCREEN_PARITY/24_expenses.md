# Screen 24 — Expenses

| Field | Value |
|---|---|
| GymOWl path | `/expenses/list` |
| SHG path | `/members/expenses/` (`members:expense_list`) |
| Explored date | 2026-11-24 |
| Status | Closed |

## SHG deliverable

- `Expense` model: date, amount, category, description, payment method, paid_to, created_by.
- List with date range, category, and “recorded by” staff filters + total amount.
- Add / edit forms; delete with POST confirmation.
- Sidebar **Expenses** under Reports (Expense view or Member view fallback).
- `Expense` permissions seeded in default roles / permission matrix.

## Post-implement verification

| ID | Feature | Result | Notes |
|---|---|---|---|
| E1 | CRUD | closed | List, add, edit, delete confirm |
| E2 | Filters + total | closed | Date, category, staff, sum |
| E3 | Sidebar nav | closed | Reports section |
| E4 | GymOWl re-verify | deferred | Browser side-by-side pending when GymOWl available |

### Remaining / deferred

- Side-by-side GymOWl visual/compare pass; optional export if GymOWl has it.

### Ready for next screen?

- [x] Yes