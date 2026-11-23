# Our Application — Existing Features & Capabilities

This document catalogs all functional capabilities confirmed to exist in our application during this audit.

| ID | Feature Name | Route | Classification | Status & Observed Behavior |
|---|---|---|---|---|
| OUR-001 | Member Directory | `/members/` | OBSERVED | Renders table of members with GP/PP status and expiration dates. |
| OUR-002 | Registration Series Filter | `/members/` | OBSERVED | Filters by A, B, C, D, E, UQ, and Numeric series. |
| OUR-003 | Program Type Filter | `/members/` | OBSERVED | Filters by General Programme (GP) and Personal Programme (PP). |
| OUR-004 | Gender & Birthday Filter | `/members/` | OBSERVED | Filters by gender categories and flags members with birthdays today. |
| OUR-005 | Advanced Expiry Sorting | `/members/` | OBSERVED | Sorts by expiry soonest, latest, recently expired, or expired longest ago. |
| OUR-006 | Member Registration Form | `/members/add/` | OBSERVED | Form with Series, Program, Personal Info, Referral, Plan, and Payment fields. |
| OUR-007 | Referral Reward Business Rule | `/members/add/` | OBSERVED | Grants +1 month to referrer if new membership is at least 12 months. |
| OUR-008 | Real-Time Biometric Punch Feed | `/dashboard/` | OBSERVED | Live feed of device check-ins with time, name, type (face), and PIN. |
| OUR-009 | Biometric-Only Attendance | `/members/attendance/` | OBSERVED | Attendance view driven exclusively by terminal punches. |
| OUR-010 | Unmapped Punches Queue | `/members/punches/unmapped/`| OBSERVED | Renders unmatched punches with member selection and linking controls. |
| OUR-011 | CRM Dashboard | `/crm/` | OBSERVED | Metrics for Total Leads, New This Week, Converted, and Conversion Rate. |
| OUR-012 | Active Members Fast-Filter | `/members/active/` | OBSERVED | Dedicated filtered view for active subscriptions. |
| OUR-013 | Renewal Fast-Filter | `/members/renewal/`| OBSERVED | Dedicated filtered view for subscriptions due for renewal. |
| OUR-014 | Expired Members View | `/members/expired/`| OBSERVED | Filtered view for lapsed memberships. |
| OUR-015 | Pending Dues View | `/members/incomplete/` | OBSERVED | Filtered view for members with unpaid balances. |
