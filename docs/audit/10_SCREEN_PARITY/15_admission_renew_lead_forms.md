# Screen 15 — Admission / Renew / Lead form fields

| Field | Value |
|---|---|
| GymOWl paths | New Sale modal; `/members/profile/sale/fresh`; `/members/profile/sale/renewsale`; `/members/profile/edit`; Enquiry Add modal |
| SHG paths | `/members/add/`; `/members/<pk>/renew/`; `/members/<pk>/edit/`; `/crm/leads/add/` |
| Explored date | 2026-11-25 |
| Status | **Implemented** — gaps/partials closed; E2E verified |

**Side inventories (do not mix):**

- GymOWl only: [`15_admission_renew_lead_forms_GYMOWL_ONLY.md`](15_admission_renew_lead_forms_GYMOWL_ONLY.md)
- SHG only: [`15_admission_renew_lead_forms_SHG_ONLY.md`](15_admission_renew_lead_forms_SHG_ONLY.md)

---

## Feature matrix

| ID | Feature / field group | GymOWl | SHG | Gap | Decision | Result |
|---|---|---|---|---|---|---|
| F01 | Split First / Last name on admission | Yes | First + Last on add + edit | closed | implement | **closed** |
| F02 | Mobile required on admission | Yes | Required | closed | implement | **closed** |
| F03 | Gender / DOB on admission | Required | Required | closed | implement | **closed** |
| F04 | Member referral on admission | Optional/required by surface | Optional Member Referral | match | keep | **closed** |
| F05 | Residential address on admission | Yes | Yes | closed | implement | **closed** |
| F06 | Emergency contact name/number | Yes | Add + edit (* on edit) | closed | implement | **closed** |
| F07 | Client ID | Yes | Optional Client ID + reg_no shown | mapped | implement | **closed** |
| F08 | Aadhaar number text | Yes | Yes | match | — | **closed** |
| F09 | Vaccination Yes/No + upload | Yes | Yes on add/edit | closed | implement | **closed** |
| F10 | Aadhaar Card Yes/No + upload | Yes | Yes on add/edit | closed | implement | **closed** |
| F11 | GSTIN / Firm name / employee / address | Yes | Yes | closed | implement | **closed** |
| F12 | Invoice date + Payment date | Yes | Payment + renew | closed | implement | **closed** |
| F13 | Multi plan categories | 5 tabs | Package category filter + labels (incl. Transformation) | mapped | packages | **closed** |
| F14 | Trainer per plan line | Yes | Trainer on plan + renew | closed | implement | **closed** |
| F15 | Payment modes Online/Wallet/Cheque/Cash/Other + card/UPI detail | Yes | Extended methods + bank/cheque/approve/card/UPI | closed | implement | **closed** |
| F16 | Apply Taxes CGST/SGST UI | Yes | Apply Taxes toggle → package tax_split | closed | implement | **closed** |
| F17 | Coupon on sale/renew | Yes | Yes | match | — | **closed** |
| F18 | Remaining amount + due date | Yes | Rem Amount + Remaining Amount Due Date | closed | implement | **closed** |
| F19 | Generate invoice checkbox | Yes | Checkbox; allocates invoice # when on | closed | implement | **closed** |
| F20 | Enquiry: Gym Services + Lead Type required | Yes | Required on lead add | closed | implement | **closed** |
| F21 | Enquiry: trial start/end required | Yes | Schedule Start/End Trial required | closed | implement | **closed** |
| F22 | Enquiry extras (marital, anniversary, occupation, health, …) | Yes | Full set on lead form | closed | implement | **closed** |
| F23 | Enquiry follow-up Type + Convertibility + Comments | Yes | Required on follow-up form | closed | implement | **closed** |
| F24 | Renew entry from membership | Yes | `/members/<pk>/renew/` | match | — | **closed** |
| F25 | Edit profile emergency + marital + anniversary + docs/GST | Yes | Expanded edit profile | closed | implement | **closed** |

---

## Post-implement verification (2026-11-25)

| Step | Result |
|---|---|
| Migrations `members.0033` + `crm.0007` | Applied |
| UI: `/members/add/?reset=1` personal fields (F01–F11) | Live — first/last, mobile*, gender*, DOB*, vax/Aadhaar, GST/firm, address, emergency |
| Wizard plan: category filter + trainer (F13–F14) | Live |
| Wizard payment: tax/invoice/due/modes (F12, F15–F19) | Live |
| E2E create member → invoice | Member 32 + INV created; CGST/SGST stamped |
| Lead add fields F20–F22 | Live UI + POST → Lead 3 (`General Training` / `Hot` / trial dates) |
| Lead follow-up F23 | POST → Type CALL, Convertibility HOT |
| Edit profile F25/F06 | Fields rendered; POST saved emergency + marital |
| Renew F12/F14–F19 | POST ONLINE + bank + due date + invoice; redirected to invoice |

### Remaining / deferred

- None for agreed matrix. GymOWl’s exact 5-tab multi-plan cart (sell GT+PT+Group in one invoice) remains **package-based** on SHG (F13 mapped, not cloned).

### Ready for next screen?

- [x] Yes
