# Screen 03 — Follow Up data / sequence — GymOWl ONLY

| Field | Value |
|---|---|
| Path | `https://admin.gymowl.in/follow-up/list` |
| Explored | 2026-11-28 (evening re-compare) |
| Evidence | REA `list_browser_targets` + `inspect_web_page` (CDP `127.0.0.1:9222`, target `8959AB18…`); Cursor browser CDP XHR; `FollowupList-BAA1Wa7-.js` (Inertia `admin.follow-up.list`). Read-only — no Done / Edit / export. |

## Default load (no date)

- **Total Follow Ups (2017)** · **404** pages @ 5/page
- Query after Apply (empty date): `?filter_follow_up_status=&start_date=&end_date=`
- **Page 1** (observed): all **28 Nov, 2026 11:50 PM** · **PENDING**
  - Birthday ×3 (Manil Patel, Pranav Patel, Bhavesh Tholia)
  - Expired Membership ×1 (Sunil Raval — “Today membership will be expired…”)
  - Membership Renewal ×1 (Sachin Tahilramani)
- **Page 2**: mix of **27 Nov MISSED** Birthdays + **28 Nov PENDING** Renewal + **26 Nov MISSED** Birthday (not strict calendar ASC)
- **Page 404** (tail): **09 Nov 2025 MISSED** Renewal · **01 Nov 2025 DONE** Renewal — full history including DONE

## Date filter today (`start_date=end_date=2026-11-28`)

- **Total Follow Ups (32)** · 7 pages @ 5/page
- Page 1 same today’s Birthday / Expired / Renewal mix as default page 1
- Date control is a **range** (`28-11-2026 - 28-11-2026`), not a single day field only

## List plumbing (JS)

- Inertia GET `route("admin.follow-up.list")` with `filter_follow_up_status`, `start_date`, `end_date`, `filter_name` (search)
- Status option values: PENDING=1, DONE=2, MISSED=3 (from chunk)
- Default sort behaviour (UI): **newest / current day first**, history toward last pages (consistent with id/date DESC, not oldest-first)

## Allocate / Scheduled By

- Visible rows: Allocate + Scheduled By = staff names (e.g. Ankita Ajay Pathak)

## Row menu

Edit Response · History · Done (read-only open; not clicked through)

## Not claimed from this pass

- Exact SQL ORDER BY (server-side) — only page order observed
- Full type breakdown of the 2017 / 32 totals without export
