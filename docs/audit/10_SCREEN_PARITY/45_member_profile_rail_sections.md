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

## Agreed scope (2026-12-02)

- Build RS01–RS09. **RS10 Health Assessment dropped** — replaced by our AI plans: rail shows **Workout Plan** and **Diet Plan** (saved `MemberPlan` list + Generate). Body profile is captured by the AI generator.
- Member profile must be responsive on phones.
- App sidebar hidden on member profile (GymOWl collapses its app nav); ☰ opens it as a drawer.

## Implemented

| ID | Result |
|---|---|
| RS01 | `/members/<pk>/profile/<section>/` → `MemberDetailView` with server-side section (`members/profile_sections.py`); Memberships stays at `/members/<pk>/`. Rail links are real URLs, active = `aria-current="page"` |
| RS02 | Payments: Invoice No, Invoice Date, Total (= paid + balance), Discount, Paid, Balance, Due Date, Plan Type (GYM → General Training, PP → Personal Training), Status (PAID / PARTIAL / REFUND), ⋮ Invoice / Edit / Refund / Delete |
| RS03 | Report Card: Height, Weight, Date, ⋮ View / Edit / Delete + Add Report Card |
| RS04 | Workout Plan / Diet Plan: saved AI plans (Date, Plan, kcal + macros for diet, Created By, View / PDF) + Generate |
| RS05 | Attendance History: Present Days (n) / Absent Days (n), month + year selects, prev/next, Su–Sa calendar. Absent = membership-covered day ≤ today with no check-in. Recent door check-ins kept below |
| RS06 | Biometric Details: Block from Essl / Unblock from Essl / Add Biometric post to `member_biometric` with safe `next`; Take FingerPrint disabled (capture happens at reader); last 10 reader commands |
| RS07 | `MemberNote`: Add Note + ID / Remark / Created At / Created By; Activity history modal still reachable |
| RS08 | `MemberFollowUp`: Add Follow Up (type, schedule on, membership, trainer, remarks), table with GymOWl columns, Mark done. CRM `synthetic_follow_up_response` now also writes a `MemberFollowUp` row (was session-only) |
| RS09 | `MemberDocument`: Aadhar Card + Covid Vaccination slots; jpg/jpeg/png/pdf ≤ 2 MB; Cloudinary `authenticated` when enabled, local `members/documents/` otherwise (EXE); replace / remove |
| — | `sidebar-drawer-mode` body class (base.html): app sidebar off-canvas at all widths on profile pages |
| — | Phones (<992px): rail → compact header + horizontally scrolling section chips (active chip centred); personal grid 2 cols (<992) / 1 col (<576); tables scroll horizontally |

Migration: `0066_member_notes_followups_documents` (also carries a help-text-only AlterField on `gymprofilesettings.auto_enroll_on_renewal` that was pending drift).
Tests: `members/tests/test_member_profile_sections.py` (16 with shell tests).

### Not matched
- Attendance General / Personal Training tabs — SHG attendance has no GT/PT split; single calendar.
- GymOWl uploads 100–150 KB max; SHG allows 2 MB.

## Post-implement verification (2026-12-02)

Method: REA `capture_browser_scenario` connect → Comet CDP `7D7B5AF91DA202693123BF578A70B4DA`, sandbox Django on `127.0.0.1:8001` (`db_copy.sqlite3` + migration 0066; `DEVICE_COMMANDS_LIVE=False`; no Cloudinary). Member 1310. View-only on :8000 prod; writes only on sandbox.

| Check | Result |
|---|---|
| Rail click-through (10 sections) | Closed — each URL + H1/panel correct |
| Membership tabs Past ↔ Active | Closed — Past empty “No past memberships.”; Active selected again |
| Membership ⋮ | Closed — Edit, WhatsApp, Print ID Card, Upgrade, Freeze, Renew, Convert to PP, Invoice |
| Payments ⋮ | Closed — Invoice, Edit, Refund, Delete on PAID row |
| Attendance prev month | Closed — `?month=11&year=2026`, Present (0) Absent (1) |
| Add Note | Closed — row “REA UI test note…” in UI + `MemberNote` pk=1 in sandbox DB |
| Add Follow Up | Closed — row pending 10 Dec 11:30 + `MemberFollowUp` pk=1 in sandbox DB |
| App sidebar drawer a11y | Closed — closed drawer uses `inert` + `aria-hidden`; a11y tree has no “Main navigation” when closed (☰ Open menu only) |
| Documents upload labels | Closed (minor) — Submit Aadhar/Covid named; file control uses visually-hidden label (drop zone decorative) |
| Phone layout | Closed earlier — rail chips + horizontal tables (CDP device metrics) |

Still deferred: GT/PT attendance tabs; Health Assessment questionnaire (replaced by AI plans by agreement).
Nothing committed yet; production needs deploy for 0066 before Notes / Follow Ups / Documents work against Supabase.
