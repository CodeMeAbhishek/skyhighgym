# SHG workflows — SMS, email, punches

Canonical short map (logic → code). Detailed Notion Memory: [Sky High Gym — SMS, email & punch workflows](https://app.notion.com/p/430cdc8b049b81b78fedfed5ff876278) (2026-12-08). Also: `CLAUDE.md`, `docs/PUNCH_INTEGRATION.md`, `textbee-firebase/SMS_GATEWAY_RUNBOOK.md`.

## Notify gates

`members/utils/notify_gates.py` — Config masters × Gym Details `notify_*`. SMS kinds map via `SMS_KIND_TO_EVENT`.

## SMS

1. `send_member_sms` (`member_sms.py`) → gates → TextBee `textbee.py` → `sms.skyhighgym.fitness`
2. Sales: `schedule_notify_after_sale` → `notify_after_sale` (`member_notify.py`)
3. Due 15/7/1 + birthday: `run_due_sms` / `run_birthday_sms`
4. Web: pg_cron → `cron_expiry_reminders` → `run_expiry_reminders_job` (`expiry_reminders.py`)
5. Desk login only (not Render): `maybe_run_member_sms_daily`
6. Logs: `MemberSmsLog`, `MemberNotifyLog` (sale + due/birthday SMS; **also** 7-day due email + owner digest from cron)
7. Payment SMS (`new` / `renew` / `upgrade` / `balance`) may append `Invoice: https://invoice.skyhighgym.fitness/i/<token>/` — dedicated host (not `app`; root hardened, no login). 30-day `InvoiceShareToken`; HTML + PDF = `_build_invoice_context` SSOT. Soft-fail omits URL if issue fails. Env: `INVOICE_SHARE_BASE_URL`. Not on due / birthday / thank-you.

Gates: `SMS_LIVE` + `SMS_TEST_PHONES` (empty + False = no member SMS).

## Email

- Member HTML: `send_member_notify_email` (`member_email.py`) + Resend via `mail.py`
- Same sale/due/birthday/owner-digest entry points as above
- Owner login: `members/signals.py` + `owner_login_email_allowed()`

## Punches

```
eSSL → adms.skyhighgym.fitness (Worker) → /iclock/* → adms_views → ingest_punch
```

PIN resolve: mapping → `client_id` → phone. Models: `AttendanceIngestEvent`, `PunchLog`, `AttendanceRecord`. Fly pull removed.
