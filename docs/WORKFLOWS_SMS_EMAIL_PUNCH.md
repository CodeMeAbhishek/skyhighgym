# SHG workflows — SMS, email, punches

Canonical short map (logic → code). Detailed Notion Memory: [Sky High Gym — SMS, email & punch workflows](https://app.notion.com/p/430cdc8b049b81b78fedfed5ff876278) (2026-12-08). Also: `CLAUDE.md`, `docs/PUNCH_INTEGRATION.md`, `textbee-firebase/SMS_GATEWAY_RUNBOOK.md`.

## Notify gates

`members/utils/notify_gates.py` — Config masters × Gym Details `notify_*`. SMS kinds map via `SMS_KIND_TO_EVENT`. Birthday and due-reminder SMS always send (`SMS_LIVE` still required). Birthday and due-reminder member email always send. Allow SMS / Allow Email still gate payment / thank-you / new-join.

## SMS

1. `send_member_sms` (`member_sms.py`) → gates → TextBee `textbee.py` → `sms.skyhighgym.fitness`
2. Sales: `schedule_notify_after_sale` → `notify_after_sale` (`member_notify.py`)
3. Due 15/7/1: `run_due_sms`. Birthday: `run_birthday_sms`
4. Web clocks (SSOT `members/utils/notify_schedule.py`): pg_cron `shg-birthday-wishes` → `cron_birthday_wishes`; pg_cron `shg-expiry-reminders` → `cron_expiry_reminders` → `run_expiry_reminders_job` (due only; does not re-send birthday)
5. Desk login only (not Render): `maybe_run_member_sms_daily` backup
6. Logs: `MemberSmsLog`, `MemberNotifyLog` (sale + due/birthday SMS; **also** 7-day due email + owner digest from cron)
7. Payment SMS (`new` / `renew` / `upgrade` / `balance`) append `Invoice: https://invoice.skyhighgym.fitness/i/<token>/` — dedicated host (not `app`; root hardened, no login). 7-day `InvoiceShareToken`; HTML + PDF = `_build_invoice_context` SSOT. Soft-fail omits URL if issue fails. Env: `INVOICE_SHARE_BASE_URL`. Not on due / birthday / thank-you / attendance follow-up.
Gates: `SMS_LIVE` + `SMS_TEST_PHONES` (empty + False = no member SMS). Payment / thank-you / new-join SMS also need Config Allow SMS and the matching Gym Details event. Birthday and due SMS ignore those UI switches. A gated-off SMS is logged `skipped` and never retried — turning SMS on does not send past actions.
Gateway: TextBee queue on Render Key Value (Upstash removed 2026-12-10) + phone recovery poll; details in the runbook § Redis.

### What members receive (as of 2026-12-10)

Templates: `_TEMPLATES` in `member_sms.py`. Payment SMS append a public invoice PDF link (`InvoiceShareToken`, restored migration `0097`).

| SMS (`kind`) | When | Trigger |
|---|---|---|
| New joining payment (`new`) | Right after the first invoice | `member_create` |
| Thank you (`thank_you`) | New joining only, after the payment SMS | `notify_after_sale` |
| Renewal payment (`renew`) | Right after a renewal invoice | renewal view |
| Upgrade payment (`upgrade`) | Right after an upgrade invoice | upgrade view |
| Balance payment (`balance`) | When pending dues are collected | pay-balance view |
| Renewal reminder (`due`) | `DUE_SMS_HOUR_IST` (default 09:00 IST), 15 / 7 / 1 days before `end_date` (3 SMS) | `run_due_sms` via pg_cron `shg-expiry-reminders` |
| Birthday (`birthday`) | `BIRTHDAY_SMS_HOUR_IST` (default 00:00 IST) on DOB, once a year | `run_birthday_sms` via pg_cron `shg-birthday-wishes` |
| Attendance follow-up (`followup`) | Once when an active member first reaches Configuration follow-up days with no check-in. A later absence after a visit can send once again. Need follow-up can resend after staff confirm. | `run_followup_sms` on the 9 AM job; manual POST from Need follow-up |

- Payment SMS carry amount, plan, duration, start and end dates, then `Invoice: https://invoice.skyhighgym.fitness/i/<token>/` so the member can open the invoice and download the PDF without logging in. From 2026-12-12 a new end date is one day before the same date next period (see `docs/MEMBERSHIP_END_DATE.md`); SMS shows the stored end date.
- Due reminders key on the old membership's `end_date`, so a member who already renewed can still get them ("Ignore if done").
- Attendance follow-up SMS follows Allow SMS. The Need follow-up button is shown only with Access Control Attendance Send SMS. Owners have that permission. If a reminder was already delivered, the button asks before sending again.
- Invoice page: **Email Invoice** sends the PDF by email. **SMS Invoice** sends the matching payment SMS with the 7-day invoice link. Same Access Control invoice permission as viewing the bill. If that payment SMS already went out, staff confirm before a resend. Allow SMS still applies.
- No SMS for add-on days, freeze, transfer, or the expiry day itself.
- Each SMS is sent once (`MemberSmsLog` dedupe on member + kind + `ref_key`).
- Gate off = `skipped`, never sent later.
- Birthday and due-reminder SMS always send (2026-12-22). Allow SMS off still skips payment, thank-you, and new-join SMS.
- Birthday email goes with the midnight birthday job. Due member email stays on the 9 AM due job (7 days before end). Both always send; Allow Email off still skips welcome / payment email.

Client explanation (plain words):

> Our software automatically messages your members from the gym phone's SIM. After a new joining, renewal, upgrade or balance payment, the member immediately gets an SMS confirming the amount, plan and dates, with a link to open the invoice PDF; new members also get a thank-you message. Renewal reminders go 15, 7 and 1 day before the membership ends, at 9 AM. Birthday wishes go at midnight when the birthday starts. Birthday wishes and due reminders always send. Payment and thank-you SMS follow Configuration (Allow SMS) and Gym Details. While payment SMS is off those messages are not sent, and turning it on does not send old messages. Keep the gateway phone on, online and charged.

Hinglish:

> Software apne aap gym ke phone ke SIM se member ko SMS bhejta hai. New joining, renewal, upgrade ya balance payment lene par member ko turant payment ka SMS jaata hai (amount, plan aur dates ke saath), aur naye member ko thank-you SMS bhi. Membership khatam hone se 15 din, 7 din aur 1 din pehle subah 9 baje renewal reminder jaata hai, aur birthday ke din raat 12 baje wish. Birthday wish aur due reminder hamesha jaate hain. Payment aur thank-you SMS Configuration (Allow SMS) aur Gym Details ke switch par depend karte hain. Payment SMS off ho to woh messages nahi jaate, aur on karne par purane SMS nahi jaate. SMS wala phone hamesha on, internet par aur charge rakhein.

## Email

- Member HTML: `send_member_notify_email` (`member_email.py`) + Resend via `mail.py`
- Birthday email: same midnight job as birthday SMS (`run_birthday_sms` / `shg-birthday-wishes`)
- Due member email: 7 days before end, on the 9 AM due job; always on
- Welcome / payment email still need Allow Email + Gym Details
- Owner digest stays Allow Owner Email + due flag
- Same sale/due/birthday/owner-digest entry points as above
- Owner login: `members/signals.py` + `owner_login_email_allowed()`

## Punches

```
eSSL → adms.skyhighgym.fitness (Worker) → /iclock/* → adms_views → ingest_punch
```

PIN resolve: mapping → `client_id` → phone. Models: `AttendanceIngestEvent`, `PunchLog`, `AttendanceRecord`. Fly pull removed.
