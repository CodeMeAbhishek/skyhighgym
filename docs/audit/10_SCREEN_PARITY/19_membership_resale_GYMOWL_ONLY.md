# 19 — Membership Resale (GymOWl ONLY)

Date: 2026-11-27 (re-inventory for R03/R06/R07/R08 polish)  
Scope: live UI only on `https://admin.gymowl.in` (no submit / save / delete / SMS).  
Member used: Bhavin Desai (`id=842372`) for Resale Plan; Due Membership via Reports nav.

## Entry

| Path | Detail |
|------|--------|
| Active Membership row `more_vert` | Resale (alongside Edit / Delete / Transfer / Freeze / Upgrade / Renew / Add-On Days / Print ID Card) |
| URL | `GET /members/profile/sale/resale?id={memberId}` |
| Wrong URL note | `?member_id=&membership_id=` yields blank shell; correct query is `id=` only |
| Submit | `POST /members/profile/sale/submit-resale` (not exercised) |
| Enquiry sibling | `POST enquiry/resale` exists in route table (CRM enquiry → resale sale for matched phone / converted member) |
| Page title | `New Sale - GymOWl` |
| H1 | **Resale Plan** |

## Shell (same family as Fresh / Renew)

Member profile chrome: back to Member Profile, Add to New Sale, Edit Profile, Memberships, Follow Ups, Payment History, Report Card, Workout/Diet History, Upload Documents, Attendance, Biometric, Health Assessment, Member Notes.

### Contact / firm block

- Client ID (editable text)
- Mobile Number* (prefilled, editable)
- Email Address (prefilled)
- Emergency Contact Name / Number
- Aadhar No.
- GSTIN No. / Firm Name / Firm Employee Name / Firm Address
- Invoice Date (prefilled today `dd-mm-yyyy`)
- Payment Date
- Member/Employee Referral (typeahead)
- Vacination* Yes/No + document upload (jpg/jpeg/png/pdf, ~100–150 kb)
- Aadhaar Card* Yes/No + document upload
- Clear Selected

### Package selection — category tabs (R03)

Tabs (role=tab): **General Training** (default selected) | **Personal Training** | **Complete Fitness** | **Group EX** | **Transformation**

- Clicking a tab replaces the package radio list for that category (verified 2026-11-27: General → Personal Training switched radios from GYM WORKOUT ids `15619–15622` to PT package ids `15717`, `15718`, `17869`).
- Per tab table columns: Name | Duration | Trainer | Cost | Start Date
- Radio select; start date disabled until selected; Select Trainer dropdown when applicable.
- Comment textarea.

### Payment / totals

- Modes: Online | Wallet | Cheque | Cash | Other
- Selected Plans Total, Total Discount, Apply Taxes* (Select Tax; CGST/SGST lines), Total Taxes, Subtotal, Surcharges, Payable Amount
- Coupon Code + Apply
- Amount Paid (₹), Remaining Amount, Total Amount
- Checkbox: “I want to make payment and generate invoice”
- Primary CTA: `₹ 0 Submit` (disabled/zero until plan selected)

## Due list — Without Resale (R07)

- Reports ▾ → **Due Membership Report** → `/report/due-membership-report?start_date=…&end_date=…`
- Filter checkbox: **Without Resale Payment** (excludes members who already have a resale payment)
- Also: Exclude Upcoming Members; date window on membership end; Generate XLS
- Full column inventory remains in `11_due_membership_GYMOWL_ONLY.md`

## Enquiry → Resale (R06)

- Enquiry / CRM flow exposes resale for a prospect: match existing member by phone (or after convert), then open Resale Plan sale shell (`enquiry/resale` submit route; not exercised).
- Intent: staff can sell a resale plan from an enquiry without hunting the member profile first.

## Dashboard Resale count (R08)

- Sales KPI card on GymOWl dashboard historically emphasizes Fresh / Renewal / PT / Upgrade / Transfer style breakdowns; a dedicated **Resale** count line was not confirmed on the sales card in prior capture. Ops still need a distinct resale tally when RESALE is a first-class payment tag (SHG stores type separately).

## Absent vs Upgrade (same session)

- No “Existing Plan Details” / credit / remaining-days block (Upgrade-only)
- No source-membership id in the URL (member id only)
- Coupon present (also on Renew/Fresh; not on Upgrade capture)

## Safety

No Resale submit, no save/delete/SMS, no live device commands. No cookies/tokens/PII copied into docs beyond demo member ids already used in parity notes.
