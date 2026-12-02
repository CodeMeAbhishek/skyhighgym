# Screen 45 — Member Profile rail sections (parity)

| Field | Value |
|---|---|
| GymOWl | `/members/profile/<section>?id=` (member 846598) |
| SHG | `/members/<pk>/` + scattered pages |
| Date | 2026-12-02 |
| Method | REA `capture_browser_scenario` (connect, Comet CDP 9222), `after_each_step: accessibility`; view-only, no submit/click on actions |

## GymOWl ONLY

Every rail item is its **own route** inside the same shell (rail + H1 + 6-cell personal grid + section panel). Exception: Health Assessment has no personal grid.

| Rail item | Route | H1 | Section content |
|---|---|---|---|
| Edit Profile | `edit` | — | Edit form (covered by earlier form-parity screens) |
| Add to New Sale | `sale/fresh?member_id=` | — | Sale wizard (covered by renew parity) |
| Memberships | `memberships` | Memberships | 7 tabs + table (screen 44) |
| Follow Ups | `followup` | Follow Ups | Table: Follow Up ID, Schedule by, Membership Type, Schedule on, Assigned Trainer, Status, ⋮ |
| Payment History | `payments` | Payments History | Table: Invoice No, Invoice Date, Total, Discount, Paid, Balance, Due Date, Plan Type, status, ⋮ |
| Report Card | `reportcard` | Report Card | Table: Height, Weight, Date, ⋮ (no add button) |
| Workout History | `workout` | Workout History | List; empty = "no-data" image |
| Diet History | `diet` | Diet History | List; empty = "no-data" image |
| Upload Documents | `document` | Documents | Two upload slots: **Aadhar Card\***, **Covid Vacination\*** (jpg/jpeg/png/pdf, 100–150 KB) + Submit |
| Attendance | `attendance` | Attendance History | Tabs General Training / Personal Training → "Present Days (n)", "Absent Days (n)" legend + month calendar with month & year selects |
| Biometric | `biometric` | Biometric | "Biometric Details": Block from Essl, Unblock from Essl, Add Biometric, Take FingerPrint |
| Health Assessment | `health-assesment` | Health Assessment | **New Assessment** button; empty "No Health Assessment Records Found". Add form = 25 questions / 13 groups (General health, Medical history, Physical limitations, Cardiovascular, Respiratory, Joint & muscular, Medication & allergies, Stress, Diet, Sleep, Exercise experience, Fitness goals, Steroid & supplement use + supplements textbox) |
| Member Notes | `notes` | Notes | **Add Note** + table: ID, Remark, Created At |

## SHG ONLY

| Rail item | Current behaviour |
|---|---|
| Edit Profile | `members:member_edit` — separate page, no rail |
| Memberships | In-shell (screen 44) |
| Follow Ups | Links to **global** CRM queue. Renewal/birthday/expired follow-up responses are stored **only in the staff browser session** (`fu_synthetic_history`) — lost on logout, invisible to other staff, nothing member-scoped |
| Payment History | Hidden pane on detail page: Date, Amount, Type, Staff, Notes, Actions |
| Report Card | `member_report_card_list` — separate page, no rail; richer model (BMI, fat %, 16 girths) |
| Workout History | `member_plan_generate` — generator page; past `MemberPlan(kind=workout)` not listed in shell |
| Diet History | `member_diet_generate` — same, `kind=diet` |
| Upload Documents | **MISSING** — no model (only Member.aadhaar text field) |
| Attendance | Hidden pane: last 30 days list (Date, Time, Method, Reader) — no calendar, no present/absent counts |
| Biometric | `member_biometric` — separate page, no rail; Register / Remove / Restore / Suspend / (disabled) Capture |
| Health Assessment | Points to report cards; `MemberBodyProfile` is one row for plan generation, not an assessment history. **No questionnaire** |
| Member Notes | Opens activity-history modal. **No notes model** |

## Gaps

| ID | Gap | Needs new data? |
|---|---|---|
| RS01 | Each rail item → own URL rendered in the shared shell (rail active state server-side, H1 per section, personal grid) | No |
| RS02 | Payment History columns → Invoice No, Invoice Date, Total, Discount, Paid, Balance, Due Date, Plan Type, Status, ⋮ | No |
| RS03 | Report Card in shell: Height, Weight, Date, ⋮ (+ keep our Add) | No |
| RS04 | Workout / Diet History in shell: list saved `MemberPlan`s, "no data" empty state | No |
| RS05 | Attendance in shell: month calendar + month/year selects + Present/Absent counts | No |
| RS06 | Biometric in shell: GymOWl's 4 actions mapped to BLOCK / UNBLOCK / ENROLL / (capture at device) | No |
| RS07 | Member Notes: Add Note + ID / Remark / Created At | **Yes** — `MemberNote` |
| RS08 | Follow Ups: member-scoped table; persist renewal/birthday/expired responses instead of session | **Yes** — `MemberFollowUp` + CRM queue writes |
| RS09 | Upload Documents: Aadhar + Covid slots | **Yes** — `MemberDocument` + Cloudinary (authenticated) / local in EXE |
| RS10 | Health Assessment: 25-question questionnaire + history list | **Yes** — `MemberHealthAssessment` |
