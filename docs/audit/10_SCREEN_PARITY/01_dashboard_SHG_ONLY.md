# Screen 01 — SHG Dashboard ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Path | `http://127.0.0.1:8000/dashboard/` |
| Explored | 2026-11-24 (post GymOWl-parity implement) |
| Side | **SHG only** |

## Page header controls

| Control | Type | Notes |
|---|---|---|
| Title “Dashboard” | heading | |
| Refresh | link/button | Reloads with current date range |
| Search & Create New Sales | search → member list | + **New Sale** → member add |
| Date range | From / To + Apply | Defaults to today–today |
| Download Member Data | link | SHG-native (permission-gated) |

## Block A — Follow Ups

- Heading: **Follow Ups ( N )**
- Card: **Follow Ups** with **Hide/Show**, Follow up Type filter, rows-per-page
- Columns: Name & Number, Follow Up Type, Follow Up Date & Time, Convertibility Status, Comment, row menu
- Row sources: open CRM follow-ups + membership renewals due ≤30 days
- Row menu: **Followup Response**, **Done** (CRM → `complete_follow_up`; renewal → session dismiss)
- Pagination: Previous / Next when needed

## Block B — Overview KPI cards

- Members (Active / Upcoming)
- Follow Ups Overview (Total / Done)
- Enquiry Overview (New Enquiries / Sales)
- Attendance (present / Absent)
- Today's Events (Birthday / Anniversary=0)
- Total Sales (Number / Amount)
- Fresh Sales / Renewal Sales
- Balance Payment (Paid / Due)
- Transformation Fresh / Renewal
- Total PT Sales
- Sales (Upgrade / Transfer)
- Fresh PT / PT Renewal
- Live Members (LIVE badge; punches last 3h)

## Block C — Charts

- Members Overview
- Lead Types (list + total)
- Members Counting by Trend (Active / Inactive / Upcoming + chart)

## SHG-native extras (kept)

- Today’s biometric check-ins + unmapped
- Analytics Dashboard (payments, renewals, revenue chart)
- Email backup / system settings
