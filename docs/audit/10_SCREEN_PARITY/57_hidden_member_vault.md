# 57 — Hidden member vault (owners + developer accounts, mobile app entry)

GBWhatsApp-style "hidden space": owners hide selected members from the whole
software. There is **no web entry point**. The vault opens only inside the
Android member-photo app (v1.1.1+4 and later; vault list-all default from v1.1.5+8). Current APK is **1.1.9+12**.

## Owner how-to (phone)

1. Sign in to the SHG member-photo app with an owner account (Ajay / Ankita) or a developer account.
2. On the member search screen, tap the gym name in the top bar **5 times within 3 seconds**.
3. First time on each account: create your own 4–6 digit vault PIN (entered twice). After that: enter your PIN.
4. **Select** tab: opens listing **all visible members** (filters off by default). Optional toggles
   **₹1 invoice** and **UQ series** (combined with OR; solid accent + tick when on), optional search.
   While a filter is on, members outside it are hidden — empty state offers **Show all members** /
   **Search all members** (turns filters off). Tick members or use the top checkbox to select **all matching**
   (every page, not just the loaded rows), then **Hide** and confirm.
5. **Hidden** tab: hidden members with search; tick and **Unhide**.
6. The vault locks when you tap the lock icon, leave the app, after 10 minutes, or when the server says it
   is locked. Staff phones never react to the taps (`can_open_vault` is false for them).

## Rules

| Rule | Detail |
|------|--------|
| Who | `is_gym_owner_exporter(user)`: gym owners + MacWin developer accounts |
| PIN | One per account: `VaultPin` (OneToOne `auth.User`, `make_password`); separate from login password |
| Lockout | 5 wrong PINs → 15 min lock for that account only (`VaultPin.failed_attempts` / `locked_until`, survives re-login) |
| Unlock | Per mobile token: `MobileStaffToken.vault_unlocked_until` (10 min, slides on each vault call) |
| Stealth | Every `/api/mobile/vault/*` call raises a plain 404 for anonymous and staff tokens |
| Audit | `MemberVisibilityLog` (hide/unhide, filter used, who, when); not in staff ActivityLog |
| Filters | ₹1 invoice = any `PaymentHistory.amount == 1.00`; UQ = `reg_no` starts with `UQ` |

## What "hidden" means

Hidden immediately (next request, no cache) from: member list / live search / profile URL (404),
desk invoice URLs and public invoice share links (404), payments, dashboard, finance totals, reports,
KPIs, every Excel/CSV export including the owner backup, Django admin lists, the normal
mobile search and detail (404 → app shows "Member not available").

Side tables filtered at the staff-visible query (their default manager stays complete so send-dedupe
jobs never re-send): message send log (SMS / WhatsApp reminder / birthday), referral report (either side
hidden), report-card list + card URLs, diet / workout recent plans, class booking list + class roster.
CRM: `Lead` has the same manager pair — leads converted into a hidden member vanish from lists, KPIs,
dashboard counts and lead URLs (`Lead.all_objects` for imports / maintenance / delete signal).

Not filtered (by design): Door access pages (reader roster, command queue) still show the person on the
reader; the free-text staff Activity log keeps any old lines written before hiding; capacity counts on
classes still count the hidden member's booked seat.

Still working for hidden members: door access, punch matching + attendance, scheduled / expiry blocks,
device reconcile, ADMS roster matching, member SMS/email reminders, reg no + invoice number allocation
(numbers are never reused), phone uniqueness on the add-member form.

## How it is built

- `members/models.py`: `Member.is_hidden` / `hidden_at` / `hidden_by`.
  `Member`, `PaymentHistory`, `MemberMembership`, `AttendanceRecord`, `PunchLog` each declare
  `all_objects = models.Manager()` **first** (default manager → reverse relations, form uniqueness,
  FK traversal stay complete) and `objects` second (filtered: `is_hidden=False` / excludes `member__is_hidden=True`).
- UI lookups by URL use `get_object_or_404(Model.objects, …)`; member CBVs set `queryset = Member.objects.all()`.
- `members/admin.py`: `VisibleMembersAdminMixin` keeps hidden rows out of `/admin/`.
- API: `members/mobile_vault_api.py`, routes in `members/mobile_urls.py`
  (`status`, `set-pin`, `unlock`, `lock`, `candidates`, `hidden`, `hide`, `unhide`).
- Flutter: `search_screen.dart` (5-tap title), `vault_pin_screen.dart`, `vault_screen.dart`,
  `member_detail_screen.dart` (404 handling), `api_client.dart`, `models.dart`, `session.dart`.
- Migrations: `0091_member_hidden_vault`, `0092_vault_pin_per_user` (per-account PIN; drops the old shared gym PIN fields).

### Paths that intentionally use `all_objects`

Door / punch: `adms_views.py`, `utils/punch_ingest.py`, `utils/attendance_from_punches.py`,
`utils/device_access.py`, `utils/device_reconcile.py`, `utils/scheduled_blocks.py`.
Numbering / uniqueness: `utils/reg_no_series.py`, `utils/reg_no_reassign.py`, `utils/invoice_series.py`,
phone checks in `forms.py`, punch manual-match clash check in `punch_views.py`.
Jobs / notify: `utils/expiry_reminders.py`, `utils/member_notify.py`, `utils/member_sms.py`,
`utils/whatsapp.py`, `utils/whatsapp_jobs.py`, `utils/membership_freeze.py`.
Per-member helpers: `membership_utils.py`, `membership_upgrade.py`, `referral_utils.py`,
`utils/collect_dues.py`, `utils/invoice_lines.py`, `utils/member_create.py`, `utils/reconcile_dues.py`.
Maintenance: every `members/management/commands/*.py`, `migration_gymowl/`.
Owner full backup and emailed backup use the same filtered managers as every other export.
Hidden members, their payments, invoice lines, and attendance stay out until unhide.

**Review rule:** grep new code for `all_objects`; it must never feed a staff-visible list, report or export.

## PIN recovery

```
py -3 manage.py reset_vault_pin --email owner@example.com   # one account
py -3 manage.py reset_vault_pin                             # every account
```

Clears that account's PIN and lockout and locks its open vault; its next vault open on the phone asks for
a new PIN. Other accounts keep their PINs. Hidden members stay hidden.

## Tests

`members/tests/test_member_vault.py` — owner-only 404s, `can_open_vault` flag, no web route, PIN /
lockout, OR filters, select-all hide + unhide logs, web + mobile surfaces, every Excel export including
the owner backup, finance totals, coupon redemption counts, punch still matches, reg / invoice / phone
not reused, no outbound mail, `reset_vault_pin`. Public share links: `test_invoice_share.py`. Digest
names: `test_expiry_reminders_notify_log.py`.

## Rollout

1. Deploy web (Render runs `migrate` → 0091, 0092).
2. Install the new APK (`mobile/member_photo/build/app/outputs/flutter-apk/app-release.apk`, v1.1.5+8)
   on the owners' phones. Older APKs keep working but cannot open the vault (pre-1.1.1) or still require a
   filter/search before listing (pre-1.1.5).
