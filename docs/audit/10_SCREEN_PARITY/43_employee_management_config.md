# 43 — Employee Management & Configuration (GymOWL parity)

**Session date:** 2026-12-01  
**Status:** ✅ Implemented

---

## GymOWL inventory

### Employee form (Edit Employee slide-over)
| Field | Notes |
|---|---|
| Photo upload | Circular avatar upload |
| First Name + Last Name | Split fields |
| Mobile Number | Required |
| Email Address | Required |
| Gender | Male / Female radio |
| Marital Status | Single / Married radio |
| Birth Date | Date picker |
| Anniversary Date | Date picker (optional) |
| Language | Dropdown (Hindi/English) |
| Gym Role | Dropdown (all roles) |
| Gym Activities | Multi-select dropdown |
| Residential Address | Textarea |
| Country / State / City | Cascading dropdowns |
| Employee Type | Shift Time (dropdown) |
| Shift 1 In / Out | Time pickers |
| Shift 2 In / Out | Time pickers (optional) |

### Employee list
| Feature | Notes |
|---|---|
| Search box | Live search by name |
| Emp ID, Name, Mobile, Activities, Role, Active | Columns |
| Active toggle | On/Off toggle per row |
| Action menu | Edit, Delete, Add to Essl, Block from Essl, UnBlock from Essl |

### Configuration page (from header dropdown)
| Section | Flags |
|---|---|
| Dashboard | Allow back date invoice |
| Member | Edit Profile, Delete Membership, Transfer, Upgrade, Freeze |
| Sales | Apply GST |
| Employee | Data Hide, Allow Owner SMS/Email, Allow SMS/Email |
| Biometric | Allow Push FingerPrint |
| Enquiry | Allow delete enquiry |
| Membership | Change start date, Add-on days, Happy Hours |
| Attendance | Allow Member Search |
| Referral | Refer by Member |
| Content | Term & Conditions textarea, Template Size, Attendance Followup days |

---

## SHG inventory (before this session)

### Employee model
- `name`, `phone`, `email`, `job_role`, `activities`, `is_active`, `user`, `notes`
- **Missing:** photo, dob, gender, marital_status, anniversary_date, joining_date, address, emergency contact, ID proof, shift times

### Configuration
- **Missing:** entire Configuration page. Feature flags didn't exist. No header dropdown entry.

---

## Gaps closed this session

### Employee model — 2 migrations

**Migration 0057:**
| Field | Type |
|---|---|
| `photo` | `ImageField` → `employees/photos/` |
| `joining_date` | `DateField` |
| `date_of_birth` | `DateField` |
| `address` | `TextField` |
| `emergency_contact_name` | `CharField(100)` |
| `emergency_contact_phone` | `CharField(20)` |
| `id_proof` | `FileField` → `employees/id_proof/` |

**Migration 0058:**
| Field | Type |
|---|---|
| `gender` | `CharField(1)` — M/F/O |
| `marital_status` | `CharField(1)` — S/M |
| `anniversary_date` | `DateField` |
| `shift1_in_time` | `TimeField` |
| `shift1_out_time` | `TimeField` |
| `shift2_in_time` | `TimeField` |
| `shift2_out_time` | `TimeField` |

### Employee form redesign
- 6-section card layout: Basic Info (with live photo preview), Personal Details, Shift Times, Emergency Contact, Documents, Status
- Gender/marital status rendered as inline radio rows (not Django `<ul>`)
- Shift 1 / Shift 2 side-by-side blocks
- `enctype="multipart/form-data"` + `request.FILES` wired in both create and edit views

### GymProfileSettings — Migration 0058 additions
15 feature flags + T&C + attendance_followup_days:
`allow_back_date_invoice`, `allow_edit_member_profile`, `allow_delete_membership`, `allow_transfer_membership`, `allow_upgrade_membership`, `allow_freeze_membership`, `apply_gst`, `allow_change_package_start_date`, `allow_addon_days`, `allow_happy_hours`, `allow_delete_enquiry`, `allow_member_search_in_attendance`, `allow_push_fingerprint`, `allow_referral`, `terms_and_conditions`, `attendance_followup_days`

### Configuration page
- New URL: `/gym-configuration/` → `members:gym_configuration_settings`
- New template: `members/templates/members/gym_configuration_settings.html`
- Originally 8 categorised sections matching GymOWL layout
- Header dropdown → **Configuration** now points to this page
- **Update 2026-12-05:** slimmed to gym-wide allow switches only — see `53_configuration_ia.md`

### Gym Details page
- Trimmed to brand/logo/contact/accent only
- Shows info banner linking to Configuration page
- **Update 2026-12-05:** must not write feature flags on POST (flag-wipe bug fixed)

### Accent color contrast fix
- `brand.py`: `_relative_luminance()` + `gym_accent_text_color()` (WCAG 2.1)
- `gym.accent_text_color` added to `brand_context()` (available in all templates)
- `shg_invoice.css`: `--inv-brand-text` CSS variable
- Invoice table headers + confirm dialog header text auto-switches black↔white

### Excel export (Employees DB sheet)
Added 14 new columns: gender, marital_status, dob, anniversary_date, joining_date, address, emergency_contact_name/phone, shift1/2 in/out times. Date columns properly indexed.

---

## Deferred / not matched

| GymOWL feature | Decision |
|---|---|
| Language dropdown | Skipped — not relevant for SHG |
| Country / State / City cascading | Replaced with single `address` textarea (simpler for Indian gym) |
| Data Hide / Allow Owner SMS / Allow Email (employee section in Config) | Skipped — SHG doesn't have SMS; email notifications handled via notify_* toggles |
| Employee ID badge (Emp ID in list) | SHG uses DB PK — displayed as Member ID equivalent |

---

## Post-implement verification

- `py -3 manage.py check` → 0 issues
- Migrations 0057 + 0058 applied to Supabase Postgres on Render
- Git commit `30e0459` pushed → Render auto-deploy triggered
