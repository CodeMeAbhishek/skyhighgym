# Forms — Admission / Renew / Lead (SHG ONLY)

| Field | Value |
|---|---|
| Explored date | 2026-11-25 |
| Evidence | Live browser + force-login POST; `members/forms.py` / `crm/forms.py` |
| Paths | `/members/add/`, `/members/<pk>/renew/`, `/members/<pk>/edit/`, `/crm/leads/add/` |

---

## A. Member admission — registration wizard (`/members/add/`)

### Step 1 — Personal

First Name* · Last Name* · Mobile Number* · Email · Gender* · Birth Date* · Client ID · Aadhar No. · Residential Address · Emergency Contact Name/Number · Marital Status · Anniversary · Vaccination* (Yes/No) + document · Aadhaar Card* (Yes/No) + document · GSTIN · Firm Name · Firm Employee Name · Firm Address · Reg no series · Member Referral

### Step 2 — Plan

Program GP/PP · Plan category filter (General / PT / Complete / Group / Transformation) · Membership package (category-labelled) · Start/end · Add-on days · Optional PP · **Trainer**

### Step 3 — Payment

Amount · Rem Amount · Coupon · Payment Method (Cash/Card/UPI/Bank Transfer/Online/Wallet/Cheque/Other) · Transaction ID · Bank Name · Cheque No · Approve Code · Type of card · Mobile/UPI/Aadhaar ref · Invoice Date · Payment Date · Remaining Amount Due Date · Apply Taxes · Generate invoice · PP payment twin fields

### Step 4 — Device

Confirm device User ID / PIN mapping

---

## B. Renew (`/members/<pk>/renew/`)

GP/PP program · Package (category-labelled) · Dates · Add-on · Amount/Rem · Coupon · Notes · Trainer · Payment method extras (same as admission) · Apply Taxes · Generate invoice · Invoice/Payment/Due dates · PP block

---

## C. Edit profile (`/members/<pk>/edit/`)

First/Last* · Mobile* · Email · Gender* · Birth Date* · Client ID (+ reg_no hint) · Emergency* · Marital · Anniversary · Address · Aadhaar no · Vaccination + docs · Aadhaar card + docs · GSTIN / Firm fields

---

## D. Lead / enquiry (`/crm/leads/add/`)

**Required:** First/Last · Phone · Gender · Source · Status · Gym Services · Lead Type · Trial start/end  

**Optional:** Alt phone, email, age, address/city/pincode, priority, assignee, interested in, budget, preferred time, trial booked/confirmed, marital, birth/anniversary, occupation, company, emergency contacts, heard about us, currently exercising, health challenges, member/other referral, personality, remarks

### Follow-up (`LeadFollowUpForm`)

Follow Up Date* · Type* · Convertibility* · Assign To · Comments*
