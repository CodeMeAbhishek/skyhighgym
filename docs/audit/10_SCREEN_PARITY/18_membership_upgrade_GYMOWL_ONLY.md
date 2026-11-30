# Screen 18 — Membership Upgrade (GymOWl ONLY)

| Field | Value |
|---|---|
| Path | `https://admin.gymowl.in/members/profile/upgrade-membership?member_id={id}&membership_id={id}` |
| Entry | Member profile → Memberships → Active Membership → `more_vert` → **Upgrade** |
| Explored date | 2026-11-27 (re-verify polish pass) |
| Safety | Opened form + package edit modal for labels only — **no Submit / no package Save** |

## Entry / chrome

- Profile strip: Back to Member Profile, Add to New Sale, Edit Profile, Memberships, Follow Ups, Payment History, Report Card, Workout/Diet History, Documents, Attendance, Biometric, Health Assessment, Member Notes
- Page title: **Upgrade Plan**
- Source membership context: Active Membership row menu also lists Edit / Delete / Transfer / Freeze / Renew / Resale / Add-On Days / Print ID Card

## Client / invoice header (top of form)

| Field | Notes |
|---|---|
| Client ID | Disabled / display |
| Mobile Number* | Disabled (prefilled) |
| Email Address | Editable |
| Emergency Contact Name / Number | Optional |
| GSTIN No. / Firm Name / Firm Employee Name / Firm Address | Optional billing |
| Invoice Date | Prefills today |
| Payment Date | Optional |

## Existing Plan Details (read-only block)

Observed on sample active membership:

| Field | Sample |
|---|---|
| Package Name | GYM WORKOUT |
| Duration | 1 Month |
| Total Sessions | 25 |
| Start Date | 24-11-2026 |
| End Date | 23-12-2026 |
| Assigned Trainer | skyhigh gym (display) |
| Paid Amount | **2857.14** (credit / remaining-value basis for upgrade math) |

CTA: **Clear Selected** (clears chosen upgrade plan radios)

## Package picker (category tabs)

- Category tabs / sections: **General Training**, Personal Training, Complete Fitness, Group Ex
- Table headers: Name / Duration / Trainer / Cost / Start Date
- Plans as radios (`gt_plan_id` on GT tab); each row shows cost + start date (start locked/read-only)
- Sample GT rows: 1M ₹3000 · 3M ₹7000 · 6M ₹11000 · 12M ₹18000
- Membership Packages catalog also has Personal Training packages (separate category tab on list)

## Payment / totals strip

- Comment
- Tender checkboxes: Online, Wallet, Cheque, Cash, Other
- **Selected Plans Total** — sum of chosen package rack
- **Upgrad Amount (Selected − existing Paid Amount)** — e.g. selected − ₹2857.14
- **Total Discount** input
- Subtotal
- **Surcharges** input
- Apply Taxes* + tax picker; CGST/SGST lines; Total Taxes
- Payable Amount / Amount Paid / Remaining Amount (+ Remaining Amount Due Date when unpaid)
- Checkbox: “I want to make payment and generate invoice”
- Primary CTA: **₹ … Submit** (amount mirrors paid/payable UI)

## Package catalog — Upgrade Days (related setting)

Opened Membership Packages → Edit Package (modal, **not saved**):

| Field | Placeholder / label |
|---|---|
| Transfer Days | Enter Transfer Days |
| **Upgrade Days** | Enter Upgrade Days |
| Freeze Frequency / Duration | Present |

Catalog MBR-009 names this “Upgrade Grace Days”. Field sits with Transfer/Freeze policy fields on the package.

## Observed pricing rule (read-only)

Selecting a higher-priced plan credits the **Existing Plan Details → Paid Amount** against the new plan total:

`upgrade_due ≈ selected_plan_total − existing_paid_amount_credit`

Discount / surcharge adjust payable after that base. Do not treat as renew or transfer.

## Related routes (from prior catalog; not all exercised)

- GET `members/profile/upgrade-membership`
- POST `members/upgrade-plan`
- Package list `membership-plan/list` (Edit Package modal)

## Not exercised (safety)

- Submit / invoice generation
- Tax apply mutations
- Package Save
- Multi-category multi-select beyond inspecting GT radios
