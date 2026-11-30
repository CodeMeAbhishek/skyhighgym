# Screen 01 — GymOWl Dashboard ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/dashboard` |
| Explored | 2026-11-24 (hard-reset pass) |
| Side | **GymOWl only** — SHG not opened during this inventory |

## Chrome / shell (visible on this screen)

- Top bar: hamburger, GYMOWL logo, notification bell, workspace/user menu (“Skyhigh Gym… / AJAY PATHAK”)
- Left sidebar (app chrome, not dashboard widgets): Dashboard (active), Enquiry, Follow Up, Members▾, Feedback Management, Reports▾, DietPlan Management, Business Setting group (Team▾, Payments, Expense Management, WhatsApp Web, Slot Management, Coupon Management, Trial Management), Setting group (Biometric, Gym Details) — full expand shows Membership Packages, Memberships, Workout Card, Membership Analytics, report children, Employees, Employee Attendance, Group Classes

## Page header controls

| Control | Type | Notes |
|---|---|---|
| Title “Dashboard” | heading | |
| Refresh | button (orange) | Reloads dashboard metrics |
| Search & Create “New Sales” | text search | Member search / create-sale entry |
| Date range | `dd/mm/yyyy - dd/mm/yyyy` | Observed default today–today (24-11-2026) |

## Block A — Follow Ups

- Heading: **Follow Ups (N)** (observed N=5)
- Card: **Follow Ups** with **Hide** and **Follow up Type** dropdown filter
- Table columns: Name & Number, Follow Up Type, Follow Up Date & Time, Convertibility Status, Comment, row menu
- Row content pattern: name + phone link; type e.g. “Membership Renewal”; datetime; status badge e.g. **Hot**; comment text (plan + renewal due)
- Row menu (`more_vert`): **Followup Response**, **Done** (mutation — not invoked)
- Pagination: Previous / numbered pages / Next; **Rows per page** (observed 5)

## Block B — Overview KPI cards (all clickable links)

### Members (blue)
- Active count
- Upcoming count

### Follow Ups Overview (orange)
- Total
- Done

### Enquiry Overview (teal)
- New Enquiries
- Sales

### Attendance (tan)
- Attendance (present)
- Absent

### Today's Events (tan)
- Birthday
- Anniversary

### Total Sales (green)
- Number
- Amount

### Fresh Sales / Renewal Sales (purple split)
- Fresh: Number, Amount
- Renewal: Number, Amount

### Balance Payment (lime)
- Paid
- Due

### Transformation Fresh / Transformation Renewal (purple split)
- Each: Number, Amount

### Total PT Sales (teal)
- Number
- Amount

### Sales (orange)
- Upgrade (x / y)
- Transfer (x / y)

### Fresh PT Sales / PT Renewal Sales (blue split)
- Each: Number (and amount where shown)

### Live Members (green)
- LIVE badge
- Live count

## Block C — Charts (below overview)

- **Members Overview** (heading)
- **Lead Types** (heading)
- **Members Counting by Trend** (heading)

## Flows observed (read-only)

1. Land on `/dashboard` → Follow Ups queue + Overview KPIs for selected date range.
2. Change date range → Apply (metrics scoped to range; exact Apply UX is the date field itself).
3. Refresh → reload.
4. Search & Create New Sales → typeahead / sale creation (not completed).
5. Click KPI card → navigates to filtered list for that metric (links present; destinations not all opened this pass).
6. Follow-up row menu → Response or Done (not clicked through).

## Explicitly NOT done this pass

- No SHG browser use
- No GymOWl mutations
- No implementation
