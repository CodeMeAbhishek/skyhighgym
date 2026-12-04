# Screen 03 — Follow Up (flat GymOWl queue)

| Field | Value |
|---|---|
| GymOWl path | `/follow-up/list` |
| SHG path | `/crm/follow-ups/` |
| Explored | 2026-11-28 |
| Status | Closed |
| Side inventories | [`03_follow_up_GYMOWL_ONLY.md`](03_follow_up_GYMOWL_ONLY.md) · [`03_follow_up_SHG_ONLY.md`](03_follow_up_SHG_ONLY.md) |

## Gap matrix

| ID | Feature | GymOWl | SHG before | Action | Result |
|---|---|---|---|---|---|
| FU01 | No Overdue / Due today KPIs | Absent | Two KPI cards | Remove KPI cards | **closed** |
| FU02 | Flat single Follow Ups table | Yes | Overdue / Due today / Upcoming sections | One table + Total Follow Ups (N) | **closed** |
| FU03 | Follow Type filter options | 9 GymOWl types | CRM/renewal/birthday/expired only | Match GymOWl labels; filter known kinds | **closed** |
| FU04 | Convertibility Type | Hot/Warm/Cold | Hot/Warm/Cold/Unknown + odd All | Hot/Warm/Cold (+ blank) | **closed** |
| FU05 | Status filter | PENDING/DONE/MISSED | Missing | Add status filter | **closed** |
| FU06 | Assigned To | Staff dropdown | Missing (My queue checkbox) | Staff select; drop My queue | **closed** |
| FU07 | Allocate To Me | Dropdown option | Checkbox | Select: blank / Allocate To Me | **closed** |
| FU08 | Date + Apply/Clear | Single date + Apply/Clear | Apply + icon Clear; no date | Date input + Apply/Clear | **closed** |
| FU09 | Search | Yes | Missing | Name/phone search | **closed** |
| FU10 | Generate XLS Report | Yes | Missing | `crm:follow_up_export` | **closed** |
| FU11 | Columns | Date/Time, Status, Type, Name&Number, Allocate, Scheduled By, Convertibility, Comment, menu | Partial | Align column set | **closed** |
| FU12 | Pagination / rows per page | Yes (default 5) | None | Paginate; per-page control | **closed** |
| FU13 | Row `more_vert` → Edit Response / History / Done | All row types | CRM only; synthetic = Done button | Same menu on every row | **closed** |

## Files changed

- `crm/services/followup_queue.py` — GymOWl filter keys, status (PENDING/DONE/MISSED), search, date
- `crm/views.py` — flat queue + export; removed overdue/today split for page render
- `crm/urls.py` — `follow_up_export`
- `crm/templates/crm/follow_up_queue.html` — GymOWl filter bar / search / XLS / total
- `crm/templates/crm/_follow_up_section.html` — GymOWl columns + more_vert on all rows
- `crm/views.py` — synthetic Edit Response / History endpoints
- `members/tests/test_phase6_crm_classes.py` — assert Total Follow Ups (not Due today)

## Deferred

- Feedback / Trial / Anniversary / Absent Member **row generators** (options shown; empty until automation exists)
- GymOWl deep-link `?filter_follow_up_status=2` alias (SHG uses `status=DONE`)

## Balance Due generator (2026-12-04)

- `kind=balance_due` from `PaymentHistory` with `rem_amount > 0`
- Dashboard + CRM Follow Up filter **Balance Due**
- Collect dues action on Dashboard row menu; clearing rem removes the row automatically

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| FU01 | **closed** | No Overdue/Due today KPI cards on SHG |
| FU02 | **closed** | Single Follow Ups table; Total Follow Ups (644) unfiltered |
| FU03 | **closed** | `?follow_type=membership_renewal` → Total 70; rows are renewals |
| FU04–FU08 | **closed** | Filter controls match GymOWl labels; Apply/Clear work |
| FU09 | **closed** | Search box present |
| FU10 | **closed** | Generate XLS Report link → `/crm/follow-ups/export/` |
| FU11 | **closed** | Column headers match GymOWl set |
| FU12 | **closed** | Rows per page 5; Page 1 of N |
| FU13 | **closed** | Expired Membership rows: more_vert → Edit Response / History / Done; Edit Response modal opens with Convertibility Status |

### GymOWl re-verify (read-only)

- `/follow-up/list` — still flat filters; no Overdue/Due today; same Follow Type / Convertibility / Status / Assigned To / Allocate To Me / date / Apply / Clear / Search / Generate XLS / Total Follow Ups

### Ready for next screen?

- [x] Yes
