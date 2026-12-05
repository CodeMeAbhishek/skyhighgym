# 52 — Owner-only settings hide (staff UI)

Date: 2026-12-05  
Owner review: Notion page “Sky High Gym — Owner review: what staff should not see” (all Yes; Door access = hide from all non-owners; §8 blank).

## GymOWl

- Sales consultant: no Configuration, Gym Details, Employees.*, Expense.*.
- Biometric list: SC has it on GymOWl; **SHG owner choice = Door access owner-only**.

## SHG (after implement)

### Hide completely (UI + server `can_manage_gym_settings`)

| Surface | Notes |
| --- | --- |
| Header → Configuration | Was `is_staff` tease → 403 |
| Setting → Door access / devices admin | Owner only |
| Setting → Gym Details | No `MemberMembership.change` bypass |
| Setting → Security / Membership / Tax & Invoice | Same helper |
| Header device status chips | **All signed-in staff** (2026-12-05 owner ask — live status only; Door access admin stays owner-only) |
| Deep links to Configuration / Devices from member biometric | Text-only for staff |

### Keep for desk

| Surface | Notes |
| --- | --- |
| Enquiry settings (header + sidebar) | **Owner-only** (2026-12-05 follow-up; was Lead.manage) |
| My Profile → Change password | **Owner-only** (staff cannot reset their own password in-app) |
| Enquiry analytics | `Lead.view` |
| Member Biometric tab / Push-Block | Desk ops |
| Analytics, Members, Attendance, Reports (view) | Unchanged — page view OK for desk |
| All report / analytics Excel+CSV buttons | **Owners + developers only**; download via owner-inbox OTP |
| Membership Analytics Excel/CSV | Same gate (`is_gym_owner_exporter` + `gate_owner_otp_file_export`) |
| CRM lead / follow-up XLS export | Same — hidden from staff UI; 403 on URL |

### Helper

`members.utils.owner_export.can_manage_gym_settings` — Gym Owner exporter path **or** `Role.manage`. Template tag: `can_manage_gym_settings`.

## Post-implement verification

- [x] Staff (SC+Rec+PT) GET `/members/gym-configuration/`, `/members/devices/`, `/members/gym-details/` → 403
- [x] Staff dashboard HTML: no Configuration / Door access / Gym Details
- [x] Owner still opens those URLs (200)
- [x] Staff still opens member list
- [ ] Live Sachin hard-refresh after deploy (confirm no Setting teaser / no Configuration in header)
- [ ] Live Sachin on Membership Analytics: no Excel/CSV buttons; `?format=csv` → 403
- [ ] Owner: Excel/CSV → OTP to owner emails → download after verify
