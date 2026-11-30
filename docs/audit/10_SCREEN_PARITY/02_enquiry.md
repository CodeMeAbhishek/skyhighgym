# Screen 02 — Enquiry / Leads (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/enquiry/list?enq_type=0` |
| SHG path | `/crm/leads/` |
| Explored date | 2026-11-24 |
| Status | **Implemented** — agreed matrix closed (deferred items remain) |

**Side inventories (do not mix):**

- GymOWl only: [`02_enquiry_GYMOWL_ONLY.md`](02_enquiry_GYMOWL_ONLY.md)
- SHG only: [`02_enquiry_SHG_ONLY.md`](02_enquiry_SHG_ONLY.md)

**REA evidence:** `EV-REA-021` (GymOWl), `EV-REA-022` / re-verify post-implement (SHG)

---

## Feature matrix (post-implement)

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| E01 | Pipeline Open / Closed cards | Yes | Yes | match | closed |
| E02 | Not Interested / Call Done / Call Not Connected cards | Yes | Yes (+ seeded statuses) | implement | closed |
| E03 | Enquiry Ratio card | Yes | Yes (Open/(Open+Closed) %) | implement | closed |
| E04 | Filters: Handled By / Trial / Gender (+ existing) | Yes | Yes (assignee, trial, gender, dates, …) | implement | closed |
| E05 | Date range Apply/Clear | Yes | Yes | match | closed |
| E06 | Search | Yes | Yes | match | closed |
| E07 | Generate XLS / Export | Yes | Yes | match | closed |
| E08 | Add Enquiry | Modal | Full-page + Quick Inquiry | defer modal | deferred |
| E09 | Bulk Assign Trainer | Yes | No | defer | deferred |
| E10 | List SMS | Yes | No | defer | deferred |
| E11 | Trial / Remark columns | Yes | Yes | implement | closed |
| E12 | Row Sale / Edit / Schedule Follow Up | Yes | Yes | match | closed |
| E13 | Named status row actions | Yes | Yes (Not Interested / Call Done / Call Not Connected) | implement | closed |
| E14 | Row Delete / SMS | Yes | No | defer | deferred |
| E15 | Rows-per-page | Yes | Yes (10/20/50) | implement | closed |

---

## Post-implement verification (2026-11-24)

| Step | Result |
|---|---|
| Seed statuses Call Done / Call Not Connected / Not Interested | Done |
| Pipeline cards + ratio on `/crm/leads/` | Live browser OK |
| Trial Booked / Confirmation / Remark columns | Live browser OK |
| Gender + Trial filters + Apply / per-page | Live browser OK |
| Named row status actions | Present in row menu |
| Deferred | Giant add modal, bulk trainer, list SMS/delete |

## Nav / redundancy pass (2026-11-24, SHG UI)

| Check | Result |
|---|---|
| Nested `crm-sidebar` removed | Closed — content uses app sidebar only |
| GymOWl Main order: Dashboard → Enquiry → Follow Up → Members | Closed |
| Add Enquiry / Quick Inquiry not in sidebar | Closed — page CTAs only |
| Status chip row removed (was duplicating Status filter + KPI cards) | Closed |
| Follow Up page: no duplicate Quick Inquiry CTA | Closed |
| Enquiry analytics / settings under Settings (not beside Enquiry) | Closed |

### Ready for Screen 03?

- [x] Yes — when you say go (Follow Up)
