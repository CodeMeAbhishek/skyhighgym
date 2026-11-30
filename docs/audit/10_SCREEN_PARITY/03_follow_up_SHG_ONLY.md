# Screen 03 — Follow Up — SHG ONLY

| Field | Value |
|---|---|
| Path | `http://127.0.0.1:8000/crm/follow-ups/` (`crm:follow_up_queue`) |
| Explored | 2026-11-28 |
| Evidence | Live browser + `crm/templates/crm/follow_up_queue.html` / `_follow_up_section.html` / `crm/views.follow_up_queue` / `crm/services/followup_queue.py` |

## Chrome / layout (post 2026-11-28 parity)

- Title **Follow Up**
- Flat filters: Follow Type · Convertibility Type · Status · Assigned To · Allocate To Me · date · Apply / Clear
- Search · **Generate XLS Report** · **Total Follow Ups (N)**
- Single **Follow Ups** table + rows-per-page (default 5) + pagination
- **No** Overdue / Due today KPI cards or sectioned lists

## Table columns

Follow Up Date & Time · Status · Follow Up Type · Name & Number · Allocate · Scheduled By · Convertibility Status · Comment · Actions

## Row actions

- CRM rows: `more_vert` → Edit Response / History / Done (+ response modal)
- Synthetic rows (renewal/birthday/expired): **Mark done** button (dismiss)

## Data sources

`build_followup_rows`: CRM `LeadFollowUp` (incomplete) + synthetic Membership Renewal / Birthday / Expired Membership. Dashboard also calls the same builder.
