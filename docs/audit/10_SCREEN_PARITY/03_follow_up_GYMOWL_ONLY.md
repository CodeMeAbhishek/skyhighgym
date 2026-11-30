# Screen 03 — Follow Up — GymOWl ONLY

| Field | Value |
|---|---|
| Path | `https://admin.gymowl.in/follow-up/list` |
| Explored | 2026-11-28 |
| Evidence | REA `inspect_web_page` + CDP DOM on target `BF99D4051D4EB595877937011C179004` (CDP `127.0.0.1:9222`); browser screenshot. Read-only. |

## Chrome / layout

- Title **Follow Up**
- **No** Overdue / Due today / Upcoming KPI cards or sectioned lists
- Flat filter row (not a labeled “Filters” card):
  - **Follow Type**
  - **Convertibility Type**
  - **Status**
  - **Assigned To**
  - **Allocate To Me**
  - Date (`dd/mm/yyyy`)
  - **Apply** / **Clear**
- **Search** text box
- **Total Follow Ups (N)** (observed N=2017)
- **Generate XLS Report**
- Single table titled **Follow Ups**
- Pagination (« Previous / pages / Next ») + **Rows per page** (default **5**)

## Filter option values (opened live)

| Control | Options observed |
|---|---|
| Follow Type | Balance Due · Enquiry · Feedback · Membership Renewal · Trial · Birthday · Anniversary · Expired Membership · Absent Member |
| Convertibility Type | Hot · Warm · Cold |
| Status | PENDING · DONE · MISSED |
| Assigned To | Staff names (e.g. SACHIN PATHARE, skyhigh gym) |
| Allocate To Me | Allocate To Me |

## Table columns

Follow Up Date & Time · Status · Follow Up Type · Name & Number · Allocate · Scheduled By · Convertibility Status · Comment · (row `more_vert`)

## Row menu (`more_vert`)

1. Edit Response  
2. History  
3. Done  

## Status / convertibility samples

- Status badge: **PENDING** (orange)
- Convertibility badge: **Hot** (red)
- Row types on page 1: Birthday, Expired Membership, Membership Renewal

## Not present

- Overdue / Due today summary cards
- Sectioned Overdue / Due today / Upcoming tables
- “My queue” checkbox (uses **Allocate To Me** + **Assigned To** instead)
