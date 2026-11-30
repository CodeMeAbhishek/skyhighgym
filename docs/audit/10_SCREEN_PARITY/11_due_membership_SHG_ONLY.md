# Screen 11 — SHG “due” surfaces ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Explored | 2026-11-27 |
| Side | **SHG only** |

## Members → Renewal (`/members/renewal/`)

- Title: **Members due for renewal**
- Filter: **Ending within** (months, default 2)
- Primary switch: **Without Resale** (`?without_resale=on`)
- Also: plan, series, gender, birthday, search, sort by nearest expiry
- Member cards with renew / view / edit / WhatsApp
- Not under Reports; no calendar start/end range; no XLS on this page

## Members → Dues (`/members/incomplete/`)

- Title: **Members with Pending Dues**
- Money outstanding — not membership end dates

## Reports → Balance Due (`/members/reports/balance-due/`)

- Remaining dues on payments; search; Excel/CSV
- Empty: “No outstanding dues found.”

## Reports → Expired (`/members/reports/expired/`)

- Already-expired memberships (no active/upcoming)
- Search; Excel/CSV

## Reports → Due Membership (`/members/reports/due-membership/`) — implemented 2026-11-27

- Reports ▾ → **Due Membership Report**
- Date from / to on membership **end** date (default today → +7 days)
- Checkboxes: **Without Resale**, **Exclude Upcoming**
- Search; Apply / Clear
- KPIs: Members, Expected business, Periods in window
- Table: Member, Plan, Start, End, Trainer, Price, Discount, Status
- Excel + CSV export
- Empty copy: “No memberships ending in this window…”

## Reports nav (other)

- Balance Due, Sales, Expired Member, Members Report Card, Coupon, Attendance

## Still not on Renewal list

- No calendar start/end (months window instead)
- No Exclude Upcoming on Renewal (report has it)
- No Closed By (SHG has no closed-by field)
