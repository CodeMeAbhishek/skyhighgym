# SHG workflows — SMS, email, punches

Canonical short map (logic → code). Detailed Notion Memory: [Sky High Gym — SMS, email & punch workflows](https://app.notion.com/p/430cdc8b049b81b78fedfed5ff876278) (updated 2026-12-24). Also: `CLAUDE.md`, `docs/PUNCH_INTEGRATION.md`, `textbee-firebase/SMS_GATEWAY_RUNBOOK.md`.

## Notify gates

`members/utils/notify_gates.py` — Config masters × Gym Details `notify_*`. SMS kinds map via `SMS_KIND_TO_EVENT`. Birthday and due-reminder SMS always send (`SMS_LIVE` still required). The automatic attendance follow-up SMS also ignores Allow SMS (2026-12-24). The Need follow-up desk button still needs Allow SMS. Birthday and due-reminder member email always send. Allow SMS / Allow Email still gate payment / thank-you / new-join / invoice SMS.

## SMS

1. `send_member_sms` (`member_sms.py`) → gates → TextBee `textbee.py` → `sms.skyhighgym.fitness`
2. Sales: `schedule_notify_after_sale` → `notify_after_sale` (`member_notify.py`)
3. Due 15/7/1: `run_due_sms`. Birthday: `run_birthday_sms`. Follow-up: `run_followup_sms`
4. Web clocks (SSOT `members/utils/notify_schedule.py`): pg_cron `shg-birthday-wishes` → `cron_birthday_wishes`; pg_cron `shg-expiry-reminders` → `cron_expiry_reminders` → `run_expiry_reminders_job` (due + follow-up; does not re-send birthday)
5. Desk login only (not Render): `maybe_run_member_sms_daily` backup
6. Logs: `MemberSmsLog`, `MemberNotifyLog` (sale + due/birthday SMS; **also** 7-day due email + owner digest from cron)
7. Payment SMS (`new` / `renew` / `upgrade` / `balance`) append `Invoice: https://invoice.skyhighgym.fitness/i/<token>/` — dedicated host (not `app`; root hardened, no login). 7-day `InvoiceShareToken`; HTML + PDF = `_build_invoice_context` SSOT. Soft-fail omits URL if issue fails. Env: `INVOICE_SHARE_BASE_URL`. Not on due / birthday / thank-you / attendance follow-up.
Gates: Render `SMS_LIVE=True` as of 2026-12-22 evening, empty `SMS_TEST_PHONES`. As of 2026-12-24 evening, Config Allow SMS is **off** (settings last saved 2026-12-23 19:22 IST). Allow Email is still off. Payment / thank-you / new-join / SMS Invoice need Config Allow SMS and the matching Gym Details event. The Need follow-up button also needs Allow SMS. Birthday, due, and the automatic attendance follow-up SMS ignore Allow SMS. A gated-off SMS is logged `skipped` and never retried — turning SMS on does not send past actions. An old follow-up `sms_gate_off` skip no longer closes that absence, so the automatic job can send it once. Tests still force `SMS_LIVE=False`.
Gateway: TextBee queue on Render Key Value (Upstash removed 2026-12-10) + phone recovery poll; details in the runbook § Redis.

### What members receive (as of 2026-12-22)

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
- The automatic attendance follow-up SMS ignores Allow SMS (2026-12-24). The Need follow-up button still needs Allow SMS, and is shown only with Access Control Attendance Send SMS. Owners have that permission. If a reminder was already delivered, the button asks before sending again.
- Invoice page: **Email Invoice** sends the PDF by email. **SMS Invoice** sends the matching payment SMS with the 7-day invoice link. Same Access Control invoice permission as viewing the bill. If that payment SMS already went out, staff confirm before a resend. Allow SMS still applies.
- No SMS for add-on days, freeze, transfer, or the expiry day itself.
- Each SMS is sent once (`MemberSmsLog` dedupe on member + kind + `ref_key`).
- Gate off = `skipped`, never sent later.
- Birthday and due-reminder SMS always send (2026-12-22). Automatic attendance follow-up SMS also ignores Allow SMS (2026-12-24). Allow SMS off still skips payment, thank-you, new-join, the Need follow-up button, and SMS Invoice.
- Owner / developer SHG Photos inbox shows the exact SMS Report body. Invoice links in that body are clickable in APK 1.1.8. Each notification preview shows the sent time at the bottom-right in APK 1.1.9.
- Birthday email goes with the midnight birthday job. Due member email stays on the 9 AM due job (7 days before end). Both always send; Allow Email off still skips welcome / payment email.

Client explanation (plain words):

> Our software automatically messages your members from the gym phone's SIM. After a new joining, renewal, upgrade or balance payment, the member immediately gets an SMS confirming the amount, plan and dates, with a link to open the invoice PDF; new members also get a thank-you message. Renewal reminders go 15, 7 and 1 day before the membership ends, at 9 AM. Birthday wishes go at midnight when the birthday starts. If an active member has not checked in for the follow-up days set in Configuration, one reminder SMS can go at 9 AM. Birthday wishes, due reminders, and the automatic absence reminder always send. Payment, thank-you, invoice SMS, and a reminder sent by hand from Need follow-up follow Configuration (Allow SMS) and Gym Details. While those are off, those messages are not sent, and turning them on does not send old messages. Keep the gateway phone on, online and charged.

Hinglish:

> Software apne aap gym ke phone ke SIM se member ko SMS bhejta hai. New joining, renewal, upgrade ya balance payment lene par member ko turant payment ka SMS jaata hai (amount, plan, dates aur invoice link ke saath), aur naye member ko thank-you SMS bhi. Membership khatam hone se 15 din, 7 din aur 1 din pehle subah 9 baje renewal reminder jaata hai, aur birthday ke din raat 12 baje wish. Agar member Configuration ke follow-up days tak gym nahi aaya, to 9 baje ek reminder SMS ja sakta hai. Birthday wish, due reminder aur automatic absence reminder hamesha jaate hain. Payment, thank-you, invoice SMS, aur Need follow-up se haath se bheja reminder Configuration (Allow SMS) aur Gym Details ke switch par depend karte hain. Allow SMS off ho to woh messages nahi jaate, aur on karne par purane SMS nahi jaate. SMS wala phone hamesha on, internet par aur charge rakhein.

## Email

- Member HTML: `send_member_notify_email` (`member_email.py`) + Resend via `mail.py`
- Birthday email: same midnight job as birthday SMS (`run_birthday_sms` / `shg-birthday-wishes`)
- Due member email: 7 days before end, on the 9 AM due job; always on
- Welcome / payment email still need Allow Email + Gym Details
- Member notify, invoice, and plan mail go To the member only. Gym Gmail is not CC'd.
- Bounce / failed delivery still emails gym Gmail (`resend_webhooks.py`) and writes an Email Report row
- Owner sale / expiry-digest alerts stay gated by Allow Owner Email + Gym Details, and are recorded on Email Report instead of gym Gmail
- Password-reset and first-time setup OTPs stay on the account that requested them
- Email Report: `/members/reports/emails/` (same view gate as SMS Report). CSV/Excel owner + OTP via SHG Photos. Hidden members stay off the report until unhide.
- Same sale/due/birthday/owner-digest entry points as above
- Owner login: `members/signals.py` + `owner_login_email_allowed()`

## Punches

```
eSSL → adms.skyhighgym.fitness (Worker) → /iclock/* → adms_views → ingest_punch
```

PIN resolve: mapping → `client_id` → phone. Models: `AttendanceIngestEvent`, `PunchLog`, `AttendanceRecord`. Fly pull removed.
