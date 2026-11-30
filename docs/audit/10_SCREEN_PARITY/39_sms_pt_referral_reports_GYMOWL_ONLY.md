# Screen 39 — SMS / PT / Referral reports (GymOWl ONLY)

| Field | Value |
|---|---|
| Explored date | 2026-11-27 |
| Mode | READ-ONLY on `https://admin.gymowl.in` |
| Catalog | REP-005 PT Sales, REP-006 PT Commission, REP-011 Referral, REP-013 SMS Delivery |
| Status | Inventory complete — no SHG edits in this pass |

## Nav (Reports ▾)

Observed under Reports:

| Label | Path |
|---|---|
| SMS Report | `/report/sms-report` |
| PT Report | `/report/pt-sales-report` (+ in-page link to commission) |
| PT Commission | `/report/pt-commission-report` |
| Referral Reports | `/report/referral-list` |

---

## 1. SMS Report — `/report/sms-report`

**URL tried:** `/report/sms-report?start_date=2026-11-01&end_date=2026-11-27`

### KPIs
- Total SMS (card; observed `0` even with rows — UI quirk)
- Remaining SMS (prepaid balance; observed `4995`)

### Filters
- Date from / to (`dd-mm-yyyy`)
- Apply / Clear
- Search textbox

### Export
- No “Generate XLS Report” button visible on this screen (unlike other reports)

### Columns
| Column | Notes |
|---|---|
| Sr No | Numeric id (e.g. 4873416) |
| Mobile Number | Recipient |
| Message | Full SMS body (renewal reminders observed) |
| Status | e.g. Delivered |
| Send | Send date |
| Delivered | Delivered date |

### Pagination
- Previous / numbered pages / Next; rows per page (5)

### Sample behaviour
- Rows present for Nov 2026 renewal-due SMS templates ending with sender tag `RZTECH`

---

## 2. PT Sales Report — `/report/pt-sales-report`

**URL tried:** `/report/pt-sales-report?start_date=2026-01-01&end_date=2026-11-27`

### KPIs / actions
- Total PT (count card; observed `10`)
- Card/link: **PT Commission** → `/report/pt-commission-report`

### Filters
- Date from / to
- Select Trainer dropdown
- Apply / Clear
- Search

### Export
- **Generate XLS Report**

### Columns
| Column | Notes |
|---|---|
| Trainer Name | e.g. YASH, Mihir Chauhan |
| Customer Name & Number | Linked name + mobile |
| Package Start Date | |
| Package End Date | |
| Total Session | Package session count |
| Attended Session | Observed often `0` |
| Amount | Package amount |
| Status | e.g. Past |

### Pagination
- Same pattern as SMS (5 rows/page)

---

## 3. PT Commission Report — `/report/pt-commission-report`

**URL tried:** `/report/pt-commission-report?start_date=2026-01-01&end_date=2026-11-27`

### Filters / export
- Same shell as PT Sales: date range, Select Trainer, Apply/Clear, Search, **Generate XLS Report**

### Columns
| Column |
|---|
| Trainer Name |
| Customer Name & Number |
| Package Start Date |
| Package End Date |
| Total Sessions |
| Attended Session |
| Commission Amount |
| Attendend Commission |

### Data
- Empty table for the date range tried (headers only)

---

## 4. Referral Report — `/report/referral-list`

**URL tried:** `/report/referral-list`

### KPIs
- Total Referrals (observed `0`)

### Filters
- Search
- Referral Type dropdown
- Date (`dd/mm/yyyy` — single picker observed in DOM)
- Apply / Clear

### Export
- **Generate XLS Report**

### Columns
| Column |
|---|
| Member Name |
| Date of Referral |
| Referred By |
| Referral Type |
| Referral Email ID |

### Data
- Empty table on explore (no referral rows for this gym)

---

## Out of scope this track
- Coupon Report (`/report/coupon-report`) — separate / OTP track
- Due Membership Report — other agent
- Invoice templates — do not touch

## Safety
- No Apply mutations beyond view filters; no XLS download executed; no SMS sends; no PII retained beyond structural inventory.
