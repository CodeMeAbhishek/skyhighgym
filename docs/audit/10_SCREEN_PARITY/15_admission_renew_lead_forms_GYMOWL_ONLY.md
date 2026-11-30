# Forms — Admission / Renew / Lead (GymOWl ONLY)

| Field | Value |
|---|---|
| Explored date | 2026-11-25 |
| Evidence | REA/CDP on `admin.gymowl.in` (Comet); JS bundle label scrape; live Renew Plan DOM |
| Safety | No save / delete / SMS / submit. No cookies/tokens/PII in this note. |

## Surfaces inventoried

| Flow | Entry | Asset / path |
|---|---|---|
| New Sale (admission identity) | Dashboard “New Sale” modal | `NewSaleModal-*.js` |
| Fresh Sale (admission + invoice) | `/members/profile/sale/fresh` | `FreshSale-*.js` / `NewSale-*.js` / shared `Sale-*.js` |
| Renew Plan | Membership row → Renew → `/members/profile/sale/renewsale` | `RenewSale-*.js` + live DOM |
| Resale | Membership row → Resale → `/members/profile/sale/resale` | `ReSale-*.js` |
| Edit Profile | `/members/profile/edit` | Live DOM |
| Add Enquiry | Enquiry list / dashboard modal | `EnquiryAddUpdate-*.js` |
| Enquiry follow-up | Enquiry row Schedule Follow Up | `EnquiryScheduleFolloup-*.js` |
| Member follow-up / note / vaccination | Members list `more_vert` | `MemberAddFollowupModal`, `MemberNoteModal`, `MemberVaccinationModal` |
| Public enquiry (QR) | Public form | `EnquiryForm-*.js` (out of staff admin scope; listed for completeness) |

---

## A. New Sale modal (admission — identity step)

**Required (*):** First Name, Last Name, Mobile Number, Gender, Birth Date, Member Referral  

**Optional:** Email Address, Remark / Summary, Residential Address  

**Actions:** Cancel, Submit → continues into Fresh Sale / invoice flow  

---

## B. Fresh Sale / Renew Plan / Resale (shared sale shell)

Live capture on **Renew Plan** (`/members/profile/sale/renewsale`). Fresh/Resale/NewSale bundles expose the same field set (title differs: Fresh Sale / Renew Plan / Resale Plan).

### Member / billing block

| Field | Required notes |
|---|---|
| Client ID | Optional |
| Mobile Number | Required (*) |
| Email Address | Optional |
| Emergency Contact Name | Optional on sale; required (*) on Edit Profile |
| Emergency Contact Number | Optional on sale; required (*) on Edit Profile |
| Aadhar No. | Optional text |
| GSTIN No. | Optional |
| Firm Name | Optional |
| Firm Employee Name | Optional |
| Firm Address | Optional |
| Invoice Date | Date |
| Payment Date | Date |
| Member/Employee Referral | Searchable select |
| Vaccination (Yes/No) | Required (*) + optional file upload |
| Aadhaar Card (Yes/No) | Required (*) + optional file upload (jpg/jpeg/png/pdf ~100–150kb) |

### Plan selection tabs

General Training · Personal Training · Complete Fitness · Group EX · Transformation  

Per plan row pattern: Name, Duration, Trainer, Cost, Start Date (radio select plan + start date).  

Comment (textarea).

### Payment & totals

| Field / control |
|---|
| Payment modes: Online, Wallet, Cheque, Cash, Other |
| Online subtypes: Credit/Debit; Type of card; Approve Code; Mobile No./UPI Id/Aadhar No.; Bank Name (* when applicable); Transaction ID (* when applicable) |
| Cheque No (when Cheque) |
| Selected Plans Total |
| Total Discount / Subtotal / Surcharges / Payable Amount |
| Coupon Code + Apply |
| Apply Taxes (*) → CGST / SGST / Total Taxes |
| Amount Paid · Remaining Amount · Remaining Amount Due Date |
| Checkbox: “I want to make payment and generate invoice” |
| Submit (amount) |

---

## C. Edit Profile

**Required (*):** Name, Mobile Number, Emergency Contact Name, Emergency Contact Number, Gender  

**Optional:** Email, Client ID, Marital Status (Single/Married), Birth Date, Anniversary Date, Residential Address  

**Action:** Save Changes (not exercised).

---

## D. Add Enquiry (`EnquiryAddUpdate`)

### Required (*)

First Name · Last Name · Mobile Number · Gender · Gym Services · Schedule Start Trial · Schedule End Trial · Lead Type  

### Sections / optional fields

| Section | Fields |
|---|---|
| Personal Info | Email, Marital Status, Birth Date, Anniversary Date, Residential Address |
| Professional Info | Occupation, Company Name, Emergency Contact Person, Emergency Contact Number |
| Gym Info | Where did you hear about us?, Are you currently exercising?, Any Health challenges? (+ describe), Assign To, Member/Employee Referral, Budget per month, Other Referral, Personality Type, Remarks / Summary |
| Trial | Book-a-trial style dates (start/end trial required in UI) |

---

## E. Follow-up / note / vaccination modals

**Enquiry Schedule Follow Up — required (*):** Follow Up Date, Type, Convertibility, Comments; also Assign To, Follow up Schedule by, Remarks/Summary  

**Member Schedule Followup — required (*):** Follow Up Date, Allocate, Type, Convertibility, To Do  

**Member Note:** Remark  

**Vaccination:** “Is Member Vaccinated (Covid-19)?” Yes/No  

---

## F. Membership row actions (context for renew)

From Active Membership `more_vert`: Edit Membership, Delete Membership, Transfer, Freeze, Upgrade, **Renew**, **Resale**, Add-On Days, Print ID Card  

Profile chrome also: Add to New Sale, Edit Profile, Memberships, Follow Ups, Payment History, Report Card, Workout/Diet History, Upload Documents, Attendance, Biometric, Health Assessment, Member Notes.
