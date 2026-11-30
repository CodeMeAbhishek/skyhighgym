# Screen 03 — Follow Up data / sequence re-compare

| Field | Value |
|---|---|
| GymOWl path | `/follow-up/list` |
| SHG path | `/crm/follow-ups/` |
| Explored | 2026-11-28 evening |
| Status | Gaps open (chrome already closed in `03_follow_up.md`) |
| Side inventories | [`03_follow_up_data_reorder_GYMOWL_ONLY.md`](03_follow_up_data_reorder_GYMOWL_ONLY.md) · [`03_follow_up_data_reorder_SHG_ONLY.md`](03_follow_up_data_reorder_SHG_ONLY.md) |
| REA | GymOWl CDP target via `127.0.0.1:9222` + FollowupList Inertia chunk |

## Gap matrix

| ID | Feature | GymOWl | SHG | Action |
|---|---|---|---|---|
| FU-D01 | Default total | **2017** (incl. historical DONE/MISSED to 2025) | **647** (open PENDING+MISSED only; 500 are CRM Enquiry FUs) | Decide: match GymOWl full history vs desk “open work”; trim fake Enquiry FUs if they should not sit in member queue |
| FU-D02 | Default page-1 sequence | **Today PENDING** first (Birthday / Expired today / Renewal) | **Oldest MISSED Expired** (Oct 29…) via heat→due ASC | Align default sort with GymOWl newest-first **or** keep business sort but surface today/PENDING first |
| FU-D03 | Today date filter count | **32** (`start_date`/`end_date`) | **73** (`date=`) — mostly 70 renewals + 3 birthdays | Tighten renewal window / rules to GymOWl “due today” set |
| FU-D04 | Sunil Raval today | **Expired Membership** PENDING (“Today membership will be expired…”) | **Membership Renewal** PENDING | Match type/comment rules for same-day expiry |
| FU-D05 | Birthday names today | Manil / Pranav / Bhavesh (same phones) | Same three names | **Aligned** |
| FU-D06 | Allocate / Scheduled By on synthetics | Staff names | — / System | Optional staff attribution parity |
| FU-D07 | Date control | Range (`start_date` + `end_date`) | Single `date` | Optional range UI (filter already supports `date_from`/`date_to` in builder) |

## Client-friendly summary

Chrome (filters, columns, XLS, row menu) already matches. What’s still different is the **desk queue**: GymOWl opens on **today’s pending work** in a ~2k historical list; SHG opens on **oldest missed expiries** and counts fewer overall, with a large Enquiry FU chunk and a fatter same-day renewal set.

## Ready to implement?

- [ ] Agree which gaps (FU-D01–D04 priority) before code
- [ ] No GymOWl writes; SHG-only changes after agreement
