# Screen 40 — Leads (Enquiry) + Follow Up deep inventory (GymOWl ONLY)

| Field | Value |
|---|---|
| App | GymOWl |
| Paths | `/enquiry/list?enq_type=*`, `/follow-up/list` |
| Explored | 2026-11-28 (Comet CDP + REA inspect; Playwright connectOverCDP menus) |
| Side | **GymOWl only** — SHG not opened this pass |
| Safety | No save / delete / SMS / Done submit. Modals opened then Escape. |
| Prior notes | `02_enquiry_GYMOWL_ONLY.md`, `15_admission_renew_lead_forms_GYMOWL_ONLY.md`, `03_follow_up.md` (matrix only) |

## A. Navigation / mental model

- Sidebar **Main**: Dashboard → **Enquiry** → **Follow Up** → Members…
- Enquiry = prospect/lead CRM pipeline (pre-member).
- Follow Up = unified **task queue** across enquiry outreach **and** member lifecycle automations (Birthday, Expired Membership, Membership Renewal, Trial, etc.).
- Live counts (this session): Open Enquiry **3**, Closed **624**, Follow Ups **2017** (paginated ~404 pages @ 5 rows).

## B. Enquiry list (`/enquiry/list`)

### Pipeline KPI cards (clickable; `enq_type` / status filters)

| Card | Live |
|---|---|
| Open Enquiry | 3 |
| Closed Enquiries | 624 |
| Not Interested | 0 |
| Call Done | 0 |
| Call Not Connected | 0 |
| Enquiry Ratio | present |

### Filters / tools

- Handled By, Lead Type, Trial Booked, Gender, Follow up
- Date range, **Apply** / **Clear**, **Search**
- **Generate XLS Report** (OTP modal asset present; not triggered this pass)
- Bulk **Assign Trainer** + Submit (not exercised)
- List-level SMS control exists in catalog / SPA (`EnquirySms`) — **not** in open-row menu this session (likely separate control / permission)

### Columns

Enquiry No. · Enquiry Date · Name & Mob. No. · Trial Booked · Trial Confirmation · Handle by · Lead Type · Remark/Summary · Created By · Action

### Row `more_vert` (Open Enquiry — observed live)

1. **Sale Enquiry**
2. **Edit Enquiry**
3. **Not Interested**
4. **Call Done**
5. **Call Not Connected**
6. **Schedule Follow Up**

SPA modules also ship **Delete** (`EnquiryDelete-*.js`) and **SMS** (`EnquirySms-*.js`) — **not visible** on open-row menu for logged-in admin this capture (permission-gated, closed-pipeline only, or alternate entry). Route table includes `enquiry/delete`, `enquiry/sms-selected-enquiry`.

Closed pipeline (`enq_type=1`): more_vert present but menu items **empty** in this capture (possible loading/role/UI quirk — UNKNOWN).

### Add Enquiry modal (opened → Escape; not submitted)

**Required (*):** First Name, Last Name, Mobile Number, Gender, Gym Services, Schedule Start Trial, Schedule End Trial, Lead Type  

**Also present:** Email, Landline, Marital Status, Birth/Anniversary, Address, Occupation/Job/Company, Emergency contact, Commitment Date, Source (“Where did you hear…”), Currently exercising?, Current Activities, Dropout Reason, Health challenges?, Fitness Goal, Book a Trial, Assign To, Personality Type, Member/Employee Referral, Budget/month, Other Referral, Remarks / Summary  

Pattern: **one dense modal**, not a wizard. Front-desk can capture walk-in in one screen.

### Schedule Follow Up (from enquiry row → Escape)

**Required (*):** Follow Up Date, Type, Convertibility, Comments  
**Optional:** Assign To  
Submit present — **not** clicked.

### Convert / sale hooks

- Row **Sale Enquiry** → paid admission path (`enquiry/sale`).
- Sibling **Resale** route exists (`enquiry/resale`) for returning prospects (see screen 19).
- Trial booking tied on form (start/end required in UI).

### APIs (route dump — mutation names listed for completeness; not called)

`enquiry/get-enq-list`, `enquiry/create`, `enquiry/store-enq`, `enquiry/delete`, `enquiry/close`, `enquiry/update-enq-status`, `enquiry/update-enq-type`, `enquiry/call-status`, `enquiry/assign-trainer`, `enquiry/sale`, `enquiry/resale`, `enquiry/export-csv`, `enquiry/sms-selected-enquiry`, `enquiry/update-interest`, …

## C. Follow Up list (`/follow-up/list`)

### Chrome

- Title **Follow Up**; total **Total Follow Ups (2017)**
- Filters: **Follow Type**, **Convertibility Type**, **Status**, **Assigned To**, **Allocate To Me**, date, Apply/Clear, Search
- **Generate XLS Report**
- No prominent “Add Follow Up” on this page — create is primarily **from Enquiry row**, **Member row Schedule Followup**, or automations

### Columns

Follow Up Date & Time · Status · Follow Up Type · Name & Number · Allocate · Scheduled By · Convertibility Status · Comment

### Row types observed (automation-heavy)

- Birthday / Birthday Wish
- Expired Membership
- Membership Renewal (plan + due date in comment)

Status sample: **PENDING**; Convertibility sample: **Hot**

### Row `more_vert` (observed live)

1. **Edit Response**
2. **History**
3. **Done**

No Delete on row menu this session. Mark-done / response / resolution routes exist: `follow-up/mark-done`, `follow-up/response`, `follow-up/resolution`, `follow-up/store-follow-up`, `follow-up/create-follow-up`, `follow-up/member-follow-up`, `follow-up/export-csv`.

### Edit Response modal (opened → Escape)

- Tabs/actions: **Edit Response**, **Response History**
- Fields: Convertibility Status, **Customer Response***, **Customer Remarks***
- Submit — not clicked

### Create variants (from prior form inventory + live)

| Entry | Required-ish fields |
|---|---|
| Enquiry Schedule Follow Up | Date*, Type*, Convertibility*, Comments*; Assign To |
| Member Schedule Followup | Date*, Allocate, Type*, Convertibility*, To Do |

## D. Permissions / roles (GymOWl) — live Access Control

Path: `/employees/access-control` (role picker: Select Role). Matrix is **capability checkboxes per module** (not exercised / not saved).

### ENQUIRIES (`enquiries`)

- Call not Connected  
- Close Enquiry  
- Edit Enquiry  
- Generate Report  
- Not Interested Enquiry  
- Open Enquiry  
- Sale Enquiry  
- Schedule Follow up  
- Send SMS  

Note: **no explicit “Add Enquiry” or “Delete Enquiry”** label on this matrix panel (Add may be bundled with Open/Edit; Delete SPA module may be unlisted or under Close).

### FOLLOWUPS (`followups`)

- Followup Done  
- Edit Response  
- Generate Report  

Related elsewhere:

- **DASHBOARD:** Followup List, Lead Type, …  
- **MEMBERS:** Schedule Followup, Send SMS, …  
- **MEMBER PROFILE:** View Followup  

Implication: GymOWl staff UX is **permission-shaped** around desk verbs (Sale / Schedule / Done / SMS), not generic CRUD.

## E. Client-operating pattern (why long-time GymOWl users feel “at home”)

1. **Pipeline cards first** — staff think in Open / Closed / call outcomes, not abstract lead statuses.
2. **Row action menu is the desk workflow** — Sale, Edit, status stamps, Schedule Follow Up without leaving list.
3. **Follow-up is a separate daily queue** — huge automated backlog + Done/Response/History; Allocate To Me for personal work.
4. **Convertibility (Hot/Warm/Cold)** sits on follow-ups, not only on lead score.
5. **Add Enquiry is modal-on-list** — stay in context; Quick capture from dashboard also exists (catalog).
6. **Export XLS** on both lists for calling campaigns.
7. **Dense forms** traded for one-screen completeness (30+ enquiry fields).

## F. Unknowns / not verified live

- When Delete / SMS appear in UI (SPA modules exist; not on open-row menu this session)
- Closed-enquiry row menu contents (empty capture quirk)
- Follow-up History panel field detail
- Whether Done requires prior Response
- Soft-delete vs hard delete for enquiry (`enquiry/delete` vs `enquiry/close`)
- Catalog **Call Failed** vs UI **Call Not Connected** naming
- Follow-up Done filter deep-link: `/follow-up/list?filter_follow_up_status=2` (dashboard KPI)

## G. Agent doc cross-check

Parallel doc inventories ([GymOWl Lead/Enquiry](4bce6fd1-4e81-4799-a4eb-4c506ef44ace), [GymOWl Follow Up](8a7ae19e-2732-471a-bca9-0b3d9a85338c)) align with this live pass; Access Control verb list and row menus here supersede their “permissions unknown” gaps.
