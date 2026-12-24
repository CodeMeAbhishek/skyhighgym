# Skyhigh Gym — Claude Code Rules

## Project
Django gym management system. Dual deploy:
- **Desk EXE** — PyInstaller, local SQLite, Windows offline
- **Web (Render)** — Gunicorn (`--workers 2`) + Supabase Postgres, live at `https://app.skyhighgym.fitness`

## Stack
- Django 5.0 / Python 3.11
- Postgres (Supabase, Transaction Pooler port 6543 for IPv4)
- WhiteNoise for static, Resend for transactional email (`noreply@skyhighgym.fitness`)
- Cloudflare (DNS, WAF, Workers) in front of Render
- eSSL X2008 biometric terminal → Cloudflare Worker → Render → Supabase

## Key apps
| App | Purpose |
|-----|---------|
| `members` | Members, memberships, attendance, punch ingest, employees, settings |
| `crm` | Enquiries, follow-ups |
| `classes` | Group classes, schedules |
| `gym_manager` | Settings, URLs, WSGI |

## Domain layout
| Domain | Points to |
|--------|-----------|
| `app.skyhighgym.fitness` | Render web service (Django) |
| `invoice.skyhighgym.fitness` | Same Render web — public invoice SMS share only (`/i/…`; root hardened) |
| `adms.skyhighgym.fitness` | Cloudflare Worker `adms-proxy` → Render |
| `skyhighgym.fitness` / `www` | (future) Vercel marketing site |

## Biometric pipeline
```
eSSL X2008 → HTTP POST → adms.skyhighgym.fitness
  → Cloudflare Worker (adms-proxy: allows only ASN 45916, adds X-ADMS-Proxy-Secret, HTTP→HTTPS)
  → Render Django /iclock/cdata.aspx  (ATTLOG punches, OPERLOG user roster, BIODATA face templates)
              /iclock/getrequest.aspx  (device polls for queued commands)
              /iclock/devicecmd.aspx   (device reports command results)
  → members/adms_views.py
```
- **Door identity SSOT:** Reader User ID / ATTLOG PIN = `Member.client_id` = **10-digit mobile** (no `+91`). Same value on `DeviceUserMapping.device_user_id`. Reg No is never the door PIN. Phone stays E.164 in DB. Agent rule: `.cursor/rules/biometric-client-id.mdc` (mirrored under `.claude/rules/`)
- Device SNs: `NCD8250200429` (Primary / Main Entrance), `NCD8250200425` (Secondary / Second Entrance)
- ATTLOG format: `PIN\tDateTime\tStatus\tVerify\tWorkCode\tReserved`
- Devices can't authenticate (SN is the only identity), so protection is at the edge: Worker `ALLOWED_ASNS=45916` (Gujarat Telelink, the only network seen in 7 days of logs) + Worker secret `ADMS_PROXY_SECRET`; Django `_from_proxy` requires its SHA-256 (`ADMS_PROXY_SECRET_SHA256` on Render) and answers 403 otherwise (reader keeps data, retries). Unknown serials are never processed. ISP change / secret rotation steps: `docs/PUNCH_INTEGRATION.md`
- Run `python manage.py setup_devices` after a DB wipe

## Live push commands (as of 2026-12-01) — DEVICE_COMMANDS_LIVE=True in production
- `DeviceCommandQueue` model: per-device queue, statuses PENDING→SENT→ACK|ASSUMED|FAILED
- `STATUS_ACK` = real hardware confirmation via `devicecmd.aspx`
- `STATUS_ASSUMED` = device re-polled after SENT — inferred success, not confirmed
- **devicecmd results (fixed 2026-12-02):** device POSTs `ID=<id>&Return=<code>&CMD=<name>` (one line per command) as **`Content-Type: application/octet-stream`** → Django's `request.POST` is EMPTY. `_devicecmd_results()` parses `request.body`. Before the fix every result was dropped, so every command showed ASSUMED. `DeviceCommandQueue.return_code` stores the device's `Return` (`-1004` = not supported by firmware)
- **BLOCK = `DATA DELETE USERINFO PIN=<pin>`** — removes the person from the reader (only deny that works on ZAM180-NF). SHG **keeps** `DeviceBioTemplate` so Restore can put the face back
- **UNBLOCK/ENROLL = `DATA UPDATE USERINFO` then each saved `DATA UPDATE BIODATA <raw_line>`** via `push_member_access()` — proven on Nayan 2026-12-02 (no re-scan when a face is on file)
- Permanent **DELETE** (remove registration / phone change / member delete) still forgets stored templates
- Soft dates (`Expires` / `StartDatetime` / `EndDatetime`) are stored by the reader but **do not deny access** on this firmware (tested live)
- Hourly cron also runs `reconcile_device_access`: batch-delete blocked members still on a roster; push active members missing from one door (name + saved face); also retries `PendingSaleDeviceSync` and covers zero-reader actives after a missed sale push
- Add-on days, upgrade, unfreeze, referral extensions call `schedule_block_for_membership` so the scheduled BLOCK tracks the real end date
- **Auto push on sale (2026-12-04; durable outbox 2026-12-15):** create / renew / upgrade call `schedule_reader_sync_after_sale()` → `PendingSaleDeviceSync` row + `transaction.on_commit` → `sync_member_reader_after_sale(..., include_userpic=False)`. Save returns after queueing USERINFO + saved BIODATA only (no Cloudinary USERPIC wait on the receipt request). Profile portrait USERPIC stays on Biometric / photo-app push. Same gates: `allow_push_fingerprint` + `auto_enroll_new_members` / `auto_enroll_on_renewal`; skips overdue rem, frozen, expired, or no PIN. Write-up: `docs/RECEIPT_SALE_DEVICE_SYNC.md`
- **Access status UI (2026-12-04):** `member.is_device_blocked` → **Blocked** / **Unblocked** badges on profile Biometric tab, full biometric page, and Memberships pane (green “Door access unblocked” / red “Door access blocked”)
- **Face relay (2026-12-02):** devices do NOT sync templates to each other. After a face enrollment the device itself POSTs `cdata.aspx?table=BIODATA` (**uppercase**, `text/plain`), line `BIODATA Pin=..\tNo=..\tIndex=..\tValid=..\tDuress=..\tType=9\tMajorVer=..\tMinorVer=..\tFormat=..\tTmp=..`. `_handle_biodata` stores it and relays to other active devices (blocked members never relayed). Bulk dumps during `DATA QUERY` are stored but not relayed
- **Reader roster (fixed 2026-12-02):** the old `C:DATA:USERINFO` / `C:DATA:ATTLOG` `pending_command` values were malformed (ADMS = `C:<numeric id>:<command>`) — removed with the unauthenticated `/iclock/trigger-*` endpoints. Now: Roster → **Refresh from reader** queues `DATA QUERY USERINFO`; the reader answers with `table=OPERLOG` lines `USER PIN=..\tName=..\tPri=..\tCard=..` → `DevicePinUser` (matched to members by `client_id` / phone digits). `Pri=14` = admin. Devices page → **Re-send punches** queues `DATA QUERY ATTLOG StartTime=..\tEndTime=..` (last 30 d)
- **Never bulk-query BIODATA** (`DATA QUERY BIODATA`): every uploaded template is relayed (2 commands each), overwriting the other reader's existing faces and queueing ~2,000 commands ahead of any BLOCK. Queue drain rate: getrequest serves 1 command per poll, but the reader re-polls right after each result (cmd 758 sent 0.4 s after 757's ACK), so ≈1 command/s. Push missing members is capped at 50 per click
- Both readers are the same model, so templates are compatible; cmd 758 (`DATA UPDATE BIODATA` → secondary) returned 0 and the face then worked there (2026-12-02)
- **Inspecting device traffic:** Cloudflare Workers observability is ON for `adms-proxy` — MCP `POST /accounts/{id}/workers/observability/telemetry/query`, filter `$metadata.service = adms-proxy`, group by `$workers.event.path` / `$workers.event.search.table`. URLs + headers are logged, bodies are not
- Reference implementation tested on real eSSL hardware: github.com/chorariagarvit/essl-sdk-nodejs (`server.js`)

## ZAM180-NF firmware limitations (confirmed 2026-12-01 / 2026-12-02)
- USERINFO fields via ADMS: **PIN, Name, Privilege, Card only** for access control that matters; Expires/StartDatetime/EndDatetime can be written and read back but are **not enforced** (Nayan entered with EndDatetime=yesterday + Expires=1)
- `DATA QUERY TIMEZONE` returns -1004 "Table not supported" — zero access scheduling on this model
- Disable-without-delete is **impossible** on this firmware via ADMS — `DATA DELETE USERINFO` is the only block mechanism
- After BLOCK, Restore can send the saved face from SHG — physical re-scan only if no `DeviceBioTemplate` is on file
- TimeZone/AccGroup fields exist on higher-end ZKTeco models only (direct-TCP SDK, not ADMS)

## Render env vars (critical)
| Var | Notes |
|-----|-------|
| `DATABASE_URL` | Supabase Transaction Pooler (port 6543) |
| `SECRET_KEY` | Fixed value — auto-generated doesn't survive redeploys |
| `PUNCH_WEBHOOK_TOKEN` | Token for `/webhooks/punch/` JSON endpoint |
| `CSRF_TRUSTED_ORIGINS` | `https://app.skyhighgym.fitness` |
| `RENDER_EXTERNAL_HOSTNAME` | Auto-set by Render |
| `RESEND_API_KEY` | Resend sending key |
| `RESEND_FROM_EMAIL` | `noreply@skyhighgym.fitness` |
| `CLIENT_API_FROM_EMAIL` | `noreply@skyhighgym.fitness` |
| `LOGIN_OTP_VIA_EMAIL` | `False` — OTP login disabled, direct password only |
| `MEMBER_PHOTOS_ENABLED` | `True` — Cloudinary photos enabled |
| `CLOUDINARY_CLOUD_NAME/API_KEY/API_SECRET/FOLDER` | Cloudinary for member + employee photos |
| `DEVICE_COMMANDS_LIVE` | `True` — biometric commands are sent to the readers |
| `ADMS_PROXY_SECRET_SHA256` | SHA-256 hex of the adms-proxy Worker secret; when set, `/iclock/` device endpoints require it |
| `SMS_LIVE` | `True` on Render as of 2026-12-22 — tests and local agent runs still force `False` |
| `TEXTBEE_BASE_URL` / `TEXTBEE_API_KEY` / `TEXTBEE_DEVICE_ID` | Self-host gateway `https://sms.skyhighgym.fitness` |
| `TEXTBEE_LOGIN_BYPASS_SECRET` | Same ≥32 char secret as TextBee API; pairing login skips Turnstile |
| `INVOICE_SHARE_BASE_URL` | `https://invoice.skyhighgym.fitness` |
| `INVOICE_SHARE_DAYS` | `7` |

## Django settings behaviour
- `IS_ON_RENDER = bool(os.environ.get('RENDER_EXTERNAL_HOSTNAME'))`
- `ALLOWED_HOSTS = ['*']` on Render (Cloudflare filters; safe)
- `SECURE_SSL_REDIRECT = False` on Render (Cloudflare terminates SSL)
- `CSRF_TRUSTED_ORIGINS` read from env var

## Login flow (as of 2026-12-01)
- **No OTPs** — login is direct email + password only
- Login field labelled "Email" — `CustomLoginForm` does email→username lookup before `authenticate()`
- `custom_login_view.py` auto-detects superuser vs staff via `user.is_superuser` / `user.is_staff`
- First-time setup redirect still active for accounts needing password setup

## Owner accounts (as of 2026-12-01)
- **Ajay Pathak** — `ajaypathak2011@gmail.com`, is_superuser=True, Employee pk=18
- **Ankita Pathak** — `skyhigh.gymfitness@gmail.com`, is_superuser=True, Employee pk=19
- Both appear on Staff page; no Delete or Deactivate buttons (protected)

## Developer accounts (as of 2026-12-01; owner-access update 2026-12-22)
- **macwinadmin** — `macwinproductions@gmail.com`, is_superuser=True. Same permission access as a gym owner, including owner screens and the Need follow-up SMS button.
- **macwinstaff** — `alphapeakmode@gmail.com`, is_staff=True. Stays on Staff permissions so desk screens can still be tested.
- Not shown as Employee records; skip all notification emails/OTPs
- `is_developer_account()` in `gym_manager/brand.py` identifies them

## RBAC / Permissions (as of 2026-12-01; addon update 2026-12-04)
- `Role`, `UserRole`, `PermissionMatrix` models in `members/models.py`
- `has_model_permission(user, model_label, action)` in `members/enhanced_permissions.py`
- 9 job roles: `gym_owner`, `branch_manager`, `front_desk`, `sales_consultant`, `receptionist`, `diet_consultant`, `personal_trainer`, `general_trainer`, `housekeeping` + `other`
- `JOB_ROLE_TO_RBAC_ROLE` dict maps job slug → RBAC Role name
- **Sales Consultant (2026-12-04):** GymOWl desk-sales matrix — members + renew/resale/upgrade, pay balance, enquiry/follow-up verbs, packages view, diet assign, reports/export; no employees/expenses/addon/freeze/transfer. Sachin Pathare (Employee pk=32) = Receptionist + Sales Consultant + Personal Trainer (GymOWl match). A 2026-12-08 20:24 IST staff-form save left him Branch Manager only (off the trainer dropdown); **restored 2026-12-10** after owner confirmation (AuditLog row records before/after). Same day the owner-approved desk ticks were saved via Access Control (developer login) on Receptionist + Sales Consultant: Member view/add/change/renew, MemberMembership view/add (+upgrade SC), PaymentHistory view/add/collect_dues, Lead view/add/change/follow-up verbs (+sale SC), AttendanceRecord view. Live crawl as Sachin: 27 pages / 306 links, zero 403. Staff names in punch feeds link to staff edit only for `_can_manage_employees`; "Change days" only for `can_manage_gym_settings`. Owner review (Notion "Owner review: what staff should not see", all items Yes, Door access = hide from all non-owners): Unlinked check-ins / unmapped punches + sync reader names are `can_manage_gym_settings` only (server + UI). Header Device Online (P/S) chips stay visible to all staff (read-only; user decision 2026-12-10). Enquiry analytics (`crm:dashboard`, `crm:analytics`) owner / settings-manager only (2026-12-11) → staff have no Setting sidebar section at all; inquiry intake Cancel → `crm:lead_list`
- **GymOWl Access Control sync:** Union of GymOWl grants + existing SHG presets (do not strip SHG extras). Receptionist keeps SHG renew/payments/leads; Personal Trainer keeps report card/shifts; Sales Consultant = GymOWl desk-sales matrix. Presets seed **on create only**; `force_sync_job_role_permissions()` defaults to **no overwrite** so owner Access Control ticks for **all** staff roles survive migrate. Pass role names (e.g. `_GYMOWL_SYNCED_JOB_ROLES` or all `_JOB_ROLE_PERMISSIONS` keys) only for explicit restore / tests. Capture: `docs/audit/imports/gymowl_access_control/` + parity `51_sachin_sales_consultant_roles.md`
- **RBAC SSOT (2026-12-04):** `Role.permissions` is sole source when a role declares a model key — no `Member.view` nav/list fallbacks for Employee/Expense/Attendance/Payments/ReportCard; Access Control POST syncs `PermissionMatrix`; Lead verbs (`sale`/`schedule_followup`/…) are real gates with EXTENDED_FALLBACK to `change`; new sale/renew also requires `MemberMembership.add`; diet assign uses `MemberPlan.change`. `ensure_default_roles` assigns job-role RBAC for linked employees and must not pile on generic Staff (OR-union leaked freeze/discount)
- **Access Control = enforcement (2026-12-10):** POST stores **every** verb explicitly (unticked = `False`). Before, an unticked extended verb (freeze/addon/upgrade/sale/invoice…) with its parent ticked was omitted and `EXTENDED_FALLBACK` granted it while the page showed it off. Save also keeps blocks not on the page (`Role`/`UserRole` manage) and writes `AuditLog(model_name='Role')` with `changed_by` + reason `Access Control save: <role>`. Live job roles were normalized the same day (page = enforcement, AuditLog "Normalize" rows). Migrate-time `ensure_*` helpers only fill **missing** keys (incl. `ensure_member_plan_role_permissions`, which used to re-tick owner-off MemberPlan verbs on Admin/Staff/Viewer). Owner-only by design (not on Access Control): exports/analytics/OTP downloads (`is_gym_owner_exporter`), gym settings, vault
- **Permission = visibility (2026-12-10):** dashboard sections are gated by `_dashboard_permissions()` (`dash_can_leads` Lead.view, `dash_can_members` Member.view, `dash_can_payments` PaymentHistory.view, `dash_can_attendance` AttendanceRecord.view); follow-up rows filtered by kind (crm→Lead, balance_due→Payments, rest→Members); none → welcome empty state. Renew on renewal/expired lists + dashboard FAB use `can_renew_member_sale` / `can_new_member_sale`; header Analytics follows its page gate. Regression: `members/tests/test_dashboard_permission_visibility.py` crawls every dashboard link per role and fails on any 403. Member list (all segment pages): Today's Attendance chip = AttendanceRecord.view, Sales / Export hub = PaymentHistory.view, row "Schedule Followup (CRM)" = Lead.add, empty-state Add = `can_new_member_sale` (Members-view-only role crawl test). Live UI check 2026-12-10: developer account 52 sidebar pages + ~400 links, zero 403; Sachin zero 403
- `seed_job_role_roles()` is idempotent — runs on `ensure_default_roles()` → auto-seeds on `migrate`
- `assign_role_for_employee(employee)` wires RBAC role from job_role
- `discount` permission action on `PaymentHistory` — hides discount/coupon fields in wizard + renewal
- **Add-on days (`MemberMembership.addon`) — owner only (2026-12-04):** True for **Gym Owner** and **Admin**; False for Branch Manager, Front Desk, Staff, etc. `ensure_membership_ops_permissions()` force-syncs the `addon` key (including True→False). Access Control UI still lists the column for manual overrides.
- Access Control page at `/members/staff/access-control/` (button on employee list)
- Staff login: email + 10-digit mobile password (`ensure_employee_login`); login (`User.is_active`) starts **off** until owner ⋮ → Activate login; RBAC on activate
- **Access Levels** (`/members/roles/`) and **User Access** (`/members/user-roles/`) pages REMOVED from codebase (2026-12-01)
- **RBAC fully tested** (2026-12-01) — Playwright browser automation, 103 screenshots, all 7 non-owner roles, zero security bypasses

## Employee protection rules (as of 2026-12-01)
- Owner (is_superuser) + developer accounts: no Delete, Activate/Deactivate login or Essl buttons in Staff page
- `emp.is_protected` annotation set in `employee_list()` via `is_developer_account()` check
- Server-side guards in `employee_delete()` and `employee_toggle_active()` raise `PermissionDenied`

## Employee model (as of 2026-12-01)
Full field list on `Employee`:
```
name, phone, email, job_role, activities
photo (ImageField → employees/photos/)
joining_date, date_of_birth, anniversary_date
gender (M/F/O), marital_status (S/M)
address, emergency_contact_name, emergency_contact_phone
id_proof (FileField → employees/id_proof/)
shift1_in_time, shift1_out_time, shift2_in_time, shift2_out_time
is_active, user (FK auth.User), notes
created_at, updated_at
```
- Migrations through: 0057 (photo/dob/address/emergency/id_proof), 0058 (gender/marital/shifts + GymProfileSettings flags)
- `EmployeeForm` uses `enctype="multipart/form-data"` and `request.FILES`
- Employee form template: `members/templates/members/staff/employee_form.html` — 6 sections

## GymProfileSettings (as of 2026-12-05)
Singleton (pk=1). Fields:
- Brand: `name`, `short_name`, `branch`, `address`, `contact`, `tagline`, `accent_color`, `logo` (legacy local), `logo_cloudinary_id` (web — Cloudinary; survives Render)
- Notifications: `notify_new_member`, `notify_membership_expiry`, `notify_payment_received` (per-event); Config masters `allow_sms` / `allow_email` / `allow_owner_email` / `allow_owner_login_email` (owner alerts = email only; no owner SMS UI)
- Attendance: `attendance_followup_days` (feeds Attendance hub “Need follow-up” KPI)
- Feature flags (desk-staff allow/deny; owners bypass via `gym_config_allows`): `allow_edit_member_profile`, `allow_back_date_invoice`, `allow_delete_membership`, `allow_transfer_membership`, `allow_upgrade_membership`, `allow_freeze_membership` (mirror of MembershipSettings), `allow_change_package_start_date`, `allow_addon_days`, `allow_delete_enquiry`, `allow_member_search_in_attendance`, `allow_referral`
- System-wide (everyone): `apply_gst`, `allow_push_fingerprint`
- Biometric automation (edited on Door access, not Configuration): `auto_enroll_new_members`, `auto_enroll_on_renewal`, `auto_block_on_expiry`, `device_block_grace_days`, `auto_block_on_freeze`, `auto_unblock_on_unfreeze`, `auto_enroll_on_transfer`, `auto_remove_on_member_delete`
- Orphan / stub: `terms_and_conditions` on profile unused (invoice terms = `GymTaxSettings.terms_all`); `allow_happy_hours` hidden until pricing exists
- Page ownership:
  - **Gym Details** (`/gym-details/`) — brand/logo/contact/notifications only (must not write feature flags)
  - **Configuration** (`/gym-configuration/`) — desk-staff allow switches + attendance follow-up days only (owners always full ops)
  - **Tax & Invoice** — `GymTaxSettings.terms_all` + GSTIN/SAC/prefix/template
  - **Membership Settings** — freeze min/max/fee/frequency + allow-freeze SSOT
  - **Door access** (`/members/devices/`) — reader list + door automation card

## Accent color system (as of 2026-12-01)
- `gym_manager/brand.py`: `_relative_luminance()` + `gym_accent_text_color()` (WCAG 2.1)
- `brand_context()` exposes `gym.accent_color` AND `gym.accent_text_color` to ALL templates
- Always use `{{ gym.accent_text_color }}` for text ON top of `{{ gym.accent_color }}` backgrounds
- **Do NOT use CSS variable chains for accent text color on rows/cells** — write it directly as an inline `style` attribute. CSS variable two-hop chains (`--inv-brand-text: var(--inv-brand-text-override, #fff)`) failed in production leaving black-on-black text. Pattern: `style="color: {{ gym.accent_text_color|default:'#ffffff' }};"` on the `<tr>`; `th`/`td` inherit it since no CSS rule overrides color on those children.

## Header dropdown (as of 2026-12-05)
Top-right profile menu (settings managers / owners — staff without Lead.manage do not see owner settings):
- **Configuration** → `/gym-configuration/` (gym-wide allow switches)
- Analytics
- Enquiry settings (owner/settings manager)
- My Profile
- Log Out

## Email (as of 2026-12-01)
- Domain `skyhighgym.fitness` verified on Resend (region: ap-northeast-1)
- DNS on Cloudflare: DKIM `resend._domainkey`, SPF `send`, MX `send`, CNAME `rsend`
- `send_client_templated_mail()` in `members/utils/mail.py`
- Legacy `EmployeeInvite` rows only — invite email/resend retired on web
- **Email Report (2026-12-24):** `/members/reports/emails/` lists automatic and desk email attempts from `MemberNotifyLog` (same view gate as SMS Report). CSV/Excel stay owner-only and OTP-gated; the code is read in SHG Photos. Member notify / invoice / plan mail go To the member only. Gym Gmail keeps bounce/fail alerts. Owner sale and expiry-digest alerts are recorded on Email Report instead of gym Gmail. Password-reset and first-time setup OTPs stay on the requesting account.

## Member photos
- Stored on Cloudinary under `sky-high-gym/members/photos/{REG}_{PK}`
- 836 existing local photos bulk-uploaded via `py -3 manage.py upload_photos_cloudinary`
- New photos uploaded at point-of-capture via `members/utils/member_photos.py`
- **Instant refresh (2026-12-10):** `member_photo_display_url` puts `Member.photo_version` in the Cloudinary **path** (`/v<n>/`, `opts['version']`). Cloudinary's CDN ignores query strings, so never cache-bust with `?v=`. Mobile `_member_photo_payload` uses the same URL (no `?v=`)

## Navigation structure (as of 2026-12-05)
```
Sidebar:
  Business Setting
    Team
      Employees          → /members/staff/
      Employee Attendance → /members/staff/attendance/  (StaffShift.view only — not Employee.view; sheet downloads owner+OTP only, hidden from desk UI)
    Payments, Expense Management, ...
  Setting
    Door access          → /members/devices/ (readers + door automation)
    Gym Details          → brand/logo/contact/notifications
    Tax & Invoice, Membership Settings, Security (owner/settings manager)
    (Access Levels + User Access REMOVED from codebase entirely)

Header dropdown (settings managers / owners):
  Configuration          → /gym-configuration/ (gym-wide allow switches)
  Analytics, Enquiry settings, My Profile, Log Out
```

## Excel exports — Employee sheet columns (as of 2026-12-01)
"Employees DB" sheet in backup exports includes:
`id, name, phone, email, job_role, activities, gender, marital_status, date_of_birth, anniversary_date, joining_date, address, emergency_contact_name, emergency_contact_phone, shift1_in_time, shift1_out_time, shift2_in_time, shift2_out_time, is_active, user_id, user_username, notes, created_at, updated_at`

## Dev rules
- TDD: failing test first, then code, run after every change
- Checkpoint commit before any refactor touching > 3 files
- No verbose logs on Render — 512 MB RAM free tier, only log errors
- EXE build: `requirements-exe.txt` only, never mix with `requirements-web.txt`
- Never commit `.env`, `db.sqlite3`, or secrets
- Run `py -3 manage.py check` after every model/URL change before committing
- **Never notify the gym owner (or live members) during tests / agent verify / local runs** — no real Resend/SMTP, TextBee SMS, or WhatsApp to owner inboxes/phones or member contacts. Use `locmem` email, mocks, and `@example.com` / fake phones. Do not run live notify management commands unless the user explicitly asked for a live send. Local `runserver`, SQLite, EXE start, and desk login can still fire live SMS if `.env` has `SMS_LIVE=True` and TextBee keys — force `SMS_LIVE=False` and disable gateway credentials before any local login. A stale `db.sqlite3` must never drive member messages. Agent rule: `.cursor/rules/no-owner-notify-in-tests.mdc` (mirrored under `.claude/rules/` and `.antigravity/rules/`).

## UI / UX rules (always apply)
When implementing or redesigning any UI (templates, CSS, page layouts, empty states, forms):
1. Load and follow `.cursor/skills/ui-ux-pro-max/SKILL.md`
2. Run `python .cursor/skills/ui-ux-pro-max/scripts/search.py "<query>" --design-system -p "Sky High Gym"` before building new surfaces
3. Apply recommendations **inside the existing SHG Bootstrap shell** (`templates/base.html` CSS variables) — do not introduce a conflicting brand theme
4. Prefer search-first hubs, clear empty/no-result copy, visible focus states, `prefers-reduced-motion` respect

## Screen parity rules (GymOWl vs SHG — always apply)
For each screen, finish **one side completely** before touching the other:
1. **GymOWl ONLY** — inventory features, buttons, flows. Don't touch SHG yet.
2. **SHG ONLY** — same inventory on our equivalent (or mark MISSING).
3. **Gap note** — write `docs/audit/10_SCREEN_PARITY/<NN>_<slug>.md` with separate sections, no blended bullets.
4. **Implement SHG only** — agreed gaps for that screen.
5. **Re-verify** — open both again, walk the matrix, fix/loop, then next screen.

Safety: `https://admin.gymowl.in` and local SHG only. No GymOWl save/delete/SMS/send. Never notify SHG owners/members during tests (see Dev rules / `no-owner-notify-in-tests.mdc`).

## Docs audit context
Files under `docs/audit/` carry the full gym management audit — reference them for feature decisions.
Parity notes numbered 01–53+ in `docs/audit/10_SCREEN_PARITY/`.

## Employee photos + documents (as of 2026-12-01)
- Photos and ID proof (Aadhaar/PAN) stored on Cloudinary: `sky-high-gym/employees/photos/emp_{pk}` and `sky-high-gym/employees/id_proof/emp_{pk}_proof` (both `type='authenticated'`)
- Utility: `members/utils/employee_photos.py` — `save_employee_photo()`, `save_employee_proof()`, `employee_photo_display_url()`, `employee_proof_display_url()`
- `Employee` model has `photo_cloudinary_id`, `id_proof_cloudinary_id`, `id_proof_filename` fields (migration 0059)
- Existing local files display as fallback if no Cloudinary ID set yet (no bulk upload command exists for employees unlike members)

## Staff login (web SSOT)
- Add staff with email + phone → `ensure_employee_login` (password = 10-digit mobile). **Staff record active** (shows in trainer dropdowns at once); **login off** (`User.is_active=False`) until owner ⋮ → **Activate login** (2026-12-10). No Active checkbox on the staff form
- ⋮ **Activate / Deactivate login** (`employee_toggle`) flips only `User.is_active` (+ revokes mobile tokens when off, runs `assign_role_for_employee` when on). Never touches `Employee.is_active` or Essl — Essl is only ⋮ Add to Essl / Block / UnBlock. Activate login also revives a legacy `Employee.is_active=False` row
- Sign-in with correct password but login off → "Your login is turned off…" (`login_turned_off`, web + mobile)
- ⋮ **Delete** (confirm modal) removes the staff row, its linked User, saved faces + roster rows for the PIN, and queues `DATA DELETE USERINFO` to every reader (`remove_employee_from_readers`). Skips readers when the PIN is also a member's `client_id` / phone
- `employee_create_invite` URL aliases `employee_create_login` (no Resend email)
- Edit staff syncs linked User email/password for desk staff only. Owner and developer passwords are never reset to the mobile number
- **Staff audit (2026-12-10):** every add / edit / create login / activate-deactivate login / Essl add-block-unblock / delete writes `AuditLog(model_name='Employee')` with before/after snapshot (`_employee_snapshot`: name, phone, email, job_roles, type, activities, is_active, login_active, is_device_blocked) + changed_by, IP, user agent, reason. Visible on Audit Log page. Before this, staff edits were only traceable from Render request logs (~7-day retention)
- Old `/staff/accept-invite/` and `/resend-invite/` show retired message only

## GymProfileSettings flag wiring status (as of 2026-12-05)
All Configuration allow switches are wired (UI + server) except `allow_happy_hours` (hidden stub — no happy-hours pricing):
- **Owners bypass staff-gated Config flags** via `members.utils.gym_config.gym_config_allows` (`is_gym_owner_exporter`) — Config limits desk staff only; Access Control still decides which staff roles may act when a switch is on
- Staff-gated: edit profile, delete/transfer/upgrade/freeze/addon membership, delete enquiry, change package start, back-date invoice, referral, attendance search
- System-wide (no owner bypass helper): `allow_push_fingerprint`, `apply_gst`
- `allow_back_date_invoice` → `min=today` on payment/invoice dates when off (staff)
- `allow_change_package_start_date` → locks package start on sale/renew forms when off (staff)
- `allow_member_search_in_attendance` → hides search box **and** `attendance_desk` ignores `?search=` when off (staff)
- `attendance_followup_days` → Attendance hub KPI “Need follow-up” (`attendance_followup_stats`)
- `allow_delete_enquiry` → list UI + `LeadDeleteView` server 403 when off (staff)
- `allow_freeze_membership` → SSOT `MembershipSettings` (Config + Membership Settings stay in sync)
- `allow_push_fingerprint` → master gate for enroll/push; automation details on Door access
- Other ops: `allow_edit_member_profile`, `allow_upgrade_membership`, `allow_addon_days`, `allow_transfer_membership`, `allow_delete_membership`, `allow_referral`
- Door automation flags → `device_access.schedule_reader_sync_after_sale` (sale outbox), scheduled expiry blocks, freeze/unfreeze, transfer, member delete
- Invoice terms → `GymTaxSettings.terms_all` via `_build_invoice_context` / `terms_for_program`

## Configuration IA (as of 2026-12-05)
- Config page sections: Member & membership · Sales & desk · Door access (push master only) · Notifications (SMS/Email masters) · Attendance follow-up
- Not on Config: terms editor, happy hours, biometric automation, GymOWl Data Hide
- Rule of thumb: Config = “may desk staff use this op?” + notification masters; Access Control = “which staff roles?” Owners always full ops.
- Gym Details POST must never rewrite absent feature-flag checkboxes (wiped gym settings before fix)
- Tests: `members/tests/test_config_ssot.py`, `members/tests/test_config_wiring.py`, `members/tests/test_gym_config_owner_bypass.py`
- Parity note: `docs/audit/10_SCREEN_PARITY/53_configuration_ia.md`
- Full day log: `docs/audit/10_SCREEN_PARITY/54_session_2026-12-05.md`

## Coupon SSOT (as of 2026-12-05)
- Helpers in `members/utils/coupons.py`: `get_usable_coupon`, `compute_discount`, `apply_coupon_to_cleaned` (and discount-only / revert)
- Sale paths (add payment, renew, upgrade, registration) stamp `discount_amount` + coupon fields via helpers — not ad-hoc form math
- Without `PaymentHistory.discount` permission, coupon/discount inputs are stripped; money fields reapplied after ModelForm `_post_clean` (otherwise `_post_clean` rewrote stamped amounts)
- Catalog CRUD + OTP export still owner-gated; **Export is not an Access Control column** (removed) — sheet/CSV/Excel downloads are owner + developer + OTP only (`is_gym_owner_exporter` / `gate_owner_otp_file_export`); Access Control save forces `export: False` on desk roles
- Tests: `members/tests/test_coupons.py`

## Workflows map (SMS / email / punches)
- Short: `docs/WORKFLOWS_SMS_EMAIL_PUNCH.md`
- Notion Memory: https://app.notion.com/p/430cdc8b049b81b78fedfed5ff876278

## TextBee / SMS (as of 2026-12-08)
- **Self-host API:** `https://sms.skyhighgym.fitness` (Cloudflare → Render TextBee Nest). SHG: `TEXTBEE_BASE_URL` + `TEXTBEE_API_KEY` (+ optional `TEXTBEE_DEVICE_ID`). Runbook: `textbee-firebase/SMS_GATEWAY_RUNBOOK.md`. UI: Setting → **SMS settings**
- Code: `textbee.py`, `member_sms.py`, `member_notify.py`, `member_email.py`, `notify_gates.py`, `expiry_reminders.py`; `manage.py send_textbee_test`
- Auto pack: new / renew / upgrade / balance payment, thank-you (new join only), due **15/7/1** (`DUE_SMS_HOUR_IST`, default 09:00 IST), birthday (`BIRTHDAY_SMS_HOUR_IST`, default 00:00 IST), attendance follow-up once per absence episode on the 9 AM job — **no add-on / freeze / transfer / expiry-day SMS**. Clocks SSOT: `members/utils/notify_schedule.py`. Full list + client wording: `docs/WORKFLOWS_SMS_EMAIL_PUNCH.md` § What members receive
- **Invoice URL in payment SMS (restored 2026-12-22):** `new`/`renew`/`upgrade`/`balance` append `Invoice: https://invoice.skyhighgym.fitness/i/<token>/` (dedicated host; root ≠ login). `InvoiceShareToken` 7d; HTML+PDF = `_build_invoice_context` SSOT. Soft-fail omits URL. Not on due/birthday/thank-you/follow-up. Env: `INVOICE_SHARE_BASE_URL`, `INVOICE_SHARE_DAYS`. Ops: CF CNAME + Render custom domain for `invoice.`
- **Invoice desk actions (2026-12-22):** invoice page **Email Invoice** sends the PDF; **SMS Invoice** sends the matching payment SMS with the 7-day link. Both need `PaymentHistory.invoice`. Resend asks first. SMS Invoice still needs Allow SMS.
- **Need follow-up SMS (2026-12-22; automatic gate lifted 2026-12-24):** one automatic SMS when an active member first reaches Config follow-up days; Need follow-up row button can resend after confirm. The automatic job ignores Allow SMS (`send_member_sms(..., ignore_allow_sms=True)`). The row button still needs Allow SMS. Button visibility = Access Control `AttendanceRecord.send_sms`. Owners and macwinadmin always see it. An old automatic `sms_gate_off` skip no longer closes the absence.
- Config masters default **False**: `allow_sms` / `allow_email` / `allow_owner_email` / `allow_owner_login_email`
- **Web schedule:** pg_cron `shg-birthday-wishes` (default 00:00 IST) → `cron_birthday_wishes` → `run_birthday_sms()`. pg_cron `shg-expiry-reminders` (default 09:00 IST) → `cron_expiry_reminders` → `run_expiry_reminders_job()` (due SMS + 7-day member email + owner digest; birthday counts only, no re-send). Apply clocks with `manage.py sync_notify_cron`. Login on Render does **not** run desk WhatsApp/SMS dailies
- **Desk/EXE only:** `maybe_run_member_sms_daily` / `maybe_run_whatsapp_daily` when `not IS_ON_RENDER`
- **Gates (2026-12-24 evening):** Render `SMS_LIVE=True`, empty `SMS_TEST_PHONES`. Config **Allow SMS is off** (live settings last saved 2026-12-23 19:22 IST), which is why the 24 Dec 09:01 IST follow-up job skipped 193 reminders. Allow Email is still off. Payment / thank-you / new-join / SMS Invoice, and the Need follow-up button, send only when Allow SMS and the matching Gym Details event are on. Birthday SMS/email, due SMS, and the automatic attendance follow-up SMS always send; due member email always sends on the 9 AM job. Tests and local agent runs still force `SMS_LIVE=False`.
- Sale notify: `schedule_notify_after_sale`; logs `MemberNotifyLog` / `MemberSmsLog`
- **Gate off = skipped, never queued:** while Allow SMS (or an event flag) is off, gated kinds (`new` / `renew` / `upgrade` / `balance` / `thank_you`, plus a manual follow-up send) log `skipped` (`sms_gate_off`) and nothing retries later. Birthday and due SMS/email ignore Allow SMS and Allow Email. The automatic follow-up job also ignores Allow SMS. A successful automatic follow-up still sends only once per absence.
- **TextBee Redis (2026-12-10):** Render Key Value (free, same workspace as the TextBee API — "Abhishek's workspace"), internal `REDIS_URL=redis://red-…:6379`. Upstash removed (Bull's default idle polling burned ~260k commands/day → hit the 500k free cap → "Failed to add SMS to queue"). Repo `CodeMeAbhishek/skyhigh-textbee` `api/src/app.module.ts` slows Bull: `BULL_DRAIN_DELAY_SEC` 300, `BULL_GUARD_INTERVAL_MS` 60000, `BULL_STALLED_INTERVAL_MS` 300000, `BULL_RETRY_PROCESS_DELAY_MS` 30000
- **Safety net:** free Key Value has no persistence; SMS rows live in Mongo first, and `RECOVERY_POLL_ENABLED=true` lets the phone claim messages still waiting after 30 min (on its 30-min heartbeat)
- **Gateway phone (gym F15, 2026-12-18):** TextBee account `skyhigh.gymfitness@gmail.com`, device **Gym SMS phone** `6b25555ef051df4a8ebc25c8`. Set TextBee battery to Allow/Unrestricted + Autostart, or FCM pushes wait until the app wakes
- **Tests / agents:** never live-notify owners/members — `no-owner-notify-in-tests.mdc`; tests force `SMS_LIVE=False`. Local login is not a test: force `SMS_LIVE=False` and disable TextBee before `runserver` / SQLite / EXE checks, or desk daily SMS can text real members.


## Dates (as of 2026-12-04)
- App-wide display: `DATE_FORMAT` / `SHORT_DATE_FORMAT` = `d-m-Y` in `gym_manager/settings.py` (DD-MM-YYYY)
- Templates and Python display helpers normalized to `d-m-Y` / `d-m-Y H:i`
- Membership end dates are inclusive (2026-12-12; formula wired 2026-12-21): `MembershipPackage.compute_end_date` and plan fallbacks use `members.utils.membership_dates` — last valid day is one day before the same date next period (start 15 Jan, 1 month → end 14 Feb). 1-day plans end on the start date. Add-on days apply after that inclusive end. Imported stored end dates are not rewritten. On 2026-12-12, 19 SHG-sold memberships that still used the old same-date end were moved one day earlier (invoice line + pending expiry block + AuditLog). On 2026-12-21, after the backend formula was actually wired, another 40 SHG-sold same-day ends were corrected the same way. Sale, renewal, and edit-membership JS subtract the same day. Door expiry still fires the morning after `end_date`; readers are not re-pushed for the date change because this firmware does not deny access from `EndDatetime`. Write-up: `docs/MEMBERSHIP_END_DATE.md`.

## Membership Remark column (as of 2026-12-04)
- Full history stays in `MemberMembership.notes` (including every add/remove/import add-on line)
- UI Remark cell (`_membership_gymowl_row.html`) shows **last non–add-on line only** via `membership_remark_for_display()` / `|membership_remark_display`
- Add-on counter column still shows `add_on_days`

## GymOWl dues / imports (as of 2026-12-04)
- Commands (local/prod code): `reconcile_gymowl_pending_dues`, `import_gymowl_shreegod_members`, `import_gymowl_delta_since`
- Helpers: `members/utils/reconcile_dues.py`
- Live DB already applied (shared Supabase): dues rem reconciled (~80→25 open rem), Shreegod + delta member imports
- Extract/commit JSON under `docs/audit/imports/` (PII — keep local, not in git)

## Invoice print (as of 2026-12-05)
- Face copied from the client's GymOWl A4 scan — spec + measurements: `docs/audit/10_SCREEN_PARITY/55_invoice_gymowl_a4_print.md`
- Shared document `_invoice_document.html` (screen, print, payment panel, email/WhatsApp PDF); styles `static/shg_invoice.css` (bump `?v=` in `invoice.html` + `payment_panel_invoice.html` on change)
- One A4 page: `@page` 8mm 6mm 12mm 6mm = `.invoice-page` padding (equal L/R 6mm; +1mm bottom vs GymOWl 11mm for printer clearance); sizes `calc(Npx * var(--inv-k|--inv-s))`; fit script in `invoice.html` shrinks k=s (min 0.5) or grows spacing; `SAFE` 0.99. Chrome runs `beforeprint` during print layout → measure at sheet width minus `@page` side margins. Never fixed height + `overflow:hidden`
- Sign-off ends ~284mm (GymOWl position); physical test print on the gym printer still pending — earlier SHG cut at ~285mm
- Comment = `PaymentHistory.notes` minus `[delta-import]` / `[import]` / `[gymowl-dues-reconcile …]` audit lines; **Print comment** checkbox (default on) → `comment=0|1` on email link / WhatsApp form (`_apply_invoice_comment_choice`)
- Email/WhatsApp PDF (xhtml2pdf): `invoice_email.html` has its own inline styles — no CSS `var()`/`calc()` (crashes); `invoice_html_to_pdf()` maps ₹ → `Rs.`
- Verify: Playwright Chrome `page.pdf` + PyMuPDF (pages = 1, "Authorized by" present); tests `members/tests/test_invoice_printing.py`
- Desk buttons on the invoice page: Print, **Email Invoice**, **SMS Invoice**, WhatsApp. Email/SMS/WhatsApp need `PaymentHistory.invoice`.

## Payment Subtotal / discount (unchanged)
- Sale UIs keep GymOWl-style **Subtotal reverse**: typing Subtotal back-calculates Discount (`list − reverse`). Partial pay still fills `rem_amount` = payable − paid. A 2026-12-04 attempt to invert that was **reverted**.

## Hidden member vault (as of 2026-12-10)
- Owners + developer accounts, **mobile app only** (5 taps on the search-screen title + **per-account** vault PIN in `VaultPin`, own 5-try / 15-min lockout). No web route/UI. API `/api/mobile/vault/*` (`members/mobile_vault_api.py`) → plain 404 for staff/anonymous
- `Member.is_hidden`; `Member` / `PaymentHistory` / `MemberMembership` / `AttendanceRecord` / `PunchLog` declare `all_objects` first (default manager) and filtered `objects` second. UI/reports/mobile/finance totals and every export, including the owner backup, use `objects`; door, punch, numbering, uniqueness, jobs, and maintenance commands use `all_objects`
- Hidden members stay out of sales totals, dashboard revenue, pending dues, coupon redemption counts, public invoice share links, and the owner expiry digest text until unhide
- New code: never feed `all_objects` into a staff-visible list/report/export; URL lookups use `get_object_or_404(Model.objects, …)`
- PIN recovery: `py -3 manage.py reset_vault_pin [--email <login email>]`. Note: `docs/audit/10_SCREEN_PARITY/57_hidden_member_vault.md`

## Member photo app (Flutter, `mobile/member_photo`, as of 2026-12-10)
- Version **1.1.9+12**; theme `lib/theme.dart` `ShgColors` mirrors `templates/base.html` (slate `#2C3E50` app bar, gym accent for tabs/chips/checkboxes)
- Owner SMS notifications show the exact SMS Report body. Invoice share links in that body are tappable, with an **Open invoice** button. Install 1.1.8 to get clickable links; 1.1.7 already shows the full SMS text from the API `detail`.
- Each notification preview shows the sent time at the bottom-right, WhatsApp-style. Install 1.1.9 for that stamp. The open message shows the full date and time in the same corner.
- Owner/developer notification bell on the home AppBar: login/logout, owner OTP codes, and SMS sent/skipped/failed logs. Staff never see it. OTP and login-alert Gmail copies are stopped.
- `lib/widgets/shg_logo.dart` — gym logo (network) on login + search header, `assets/app_icon.png` fallback; the 5-tap vault gesture wraps logo + name
- Vault Select tab lists **all visible members** with filters **off by default**; ₹1 invoice / UQ `_FilterPill` toggles only narrow the list; empty filtered result offers **Show all members** / **Search all members**

## Pending / known issues (as of 2026-12-01)
- Supabase DB password should be rotated (exposed in a prior chat) — reset in Supabase dashboard then update `DATABASE_URL` in Render
