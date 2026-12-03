# 46 — Member Profile rail options (SSOT check)

Date: 2026-12-03  
GymOWl source: Member Profile rail screenshot (Edit Profile → Notes).  
SHG target: local `/members/<pk>/` + `/profile/<section>/`.

## GymOWl ONLY (from screenshot)

Order:

1. Edit Profile  
2. Memberships  
3. Follow Ups  
4. Payment History  
5. Report Card  
6. Workout Plan  
7. Diet Plan  
8. Documents  
9. Attendance  
10. Biometric  
11. Notes  

Also: identity (photo, name, Client ID), **Add to New Sale**.

## SHG ONLY

| Option | SHG path / source | Data SSOT |
|--------|-------------------|-----------|
| Edit Profile | `members:member_edit` | `Member` fields; docs sync to `MemberDocument` |
| Memberships | `member_detail` | `MemberMembership` + package FK; Referral PT / Group Members from models |
| Follow Ups | `profile/follow-ups/` | `MemberFollowUp` + `KIND_CHOICES`; trainers = active PT/GT employees |
| Payment History | `profile/payments/` | `PaymentHistory`; type via `get_payment_type_display()`; status derived once in `_payments_context` |
| Report Card | `profile/report-card/` | `MemberReportCard` |
| Workout Plan | `profile/workout/` | `MemberPlan` kind = `KIND_WORKOUT` |
| Diet Plan | `profile/diet/` | `MemberPlan` kind = `KIND_DIET` |
| Documents | `profile/documents/` | `MemberDocument.TYPE_CHOICES` + `DOCUMENT_EXTENSIONS` |
| Attendance | `profile/attendance/` | `AttendanceRecord` + `PunchLog`; month labels from `calendar.month_name` |
| Biometric | `profile/biometric/` | `DeviceCommandLog` displays; PIN = `member.terminal_pin` |
| Notes | `profile/notes/` | `MemberNote` |

Rail titles: single dict `PROFILE_SECTIONS` in `members/profile_sections.py` (includes Edit Profile label). Panel URLs: `PROFILE_PANEL_SECTIONS`.

Client ID on rail: `member.client_id` else `member.terminal_pin` (phone-derived).

## Gaps closed this pass

- Documents upload a11y hint used hardcoded “jpg…2 MB” → now `document_hint`.  
- Plan panels compared `plan_kind == 'diet'` string → use `MemberPlan.KIND_DIET` via context.  
- Edit Profile rail label moved into `PROFILE_SECTIONS['edit_profile']`.  
- Legacy `Member.aadhaar_document` / `vaccination_document` promoted into `MemberDocument` slots (Edit Profile + Documents one store).

## Post-implement verification

| Section | HTTP | Panel H2 |
|---------|------|----------|
| Memberships `/members/1318/` | 200 | (memberships pane) |
| Edit Profile | 200 | Edit Profile page |
| Follow Ups | 200 | Follow Ups |
| Payment History | 200 | Payment History |
| Report Card | 200 | Report Card |
| Workout Plan | 200 | Workout Plan |
| Diet Plan | 200 | Diet Plan |
| Documents | 200 | Documents |
| Attendance | 200 | Attendance |
| Biometric | 200 | Biometric |
| Notes | 200 | Notes |

No `General Training` / placeholder copy found on these pages. No write performed on member 1318.
