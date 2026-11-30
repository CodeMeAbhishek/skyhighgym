# App chrome — GymOWl sidebar ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/enquiry/list?enq_type=0` (sidebar chrome) |
| Explored | 2026-11-24 (REA `inspect_web_page` + a11y) |
| Side | **GymOWl only** |
| Evidence | `docs/audit/07_EVIDENCE/EV-REA-024-GYMOWL-SIDEBAR.json` |

## Top-level order (observed)

1. **Dashboard**
2. **Enquiry**
3. **Follow Up**
4. **Members** (expandable)
5. **Feedback Management**
6. **Reports** (expandable)
7. **DietPlan Management**
8. **Business Setting** (group)
9. **Setting** (group)

## Members children

- Members
- Membership Packages
- Memberships
- Members Workout Card
- Membership Analytics

## Reports children

- Balance Due Reports
- Sales Reports
- Expired Member Report
- Members Report Card
- Due Membership Report
- SMS Report
- Attendance Report
- PT Report
- Referral Reports
- Coupon Report

## Business Setting children

- **Team** → Employees, Employee Attendance
- Payments
- Expense Management
- WhatsApp Web
- Slot Management
- Coupon Management
- Trial Management
- Group Classes

## Setting children

- Biometric
- Gym Details

## Notes

- Membership packages / memberships live **under Members**, not as Main peers of Dashboard.
- Payments & Expenses sit under **Business Setting**, not under Reports.
- Biometric sits under **Setting**, not Main.
