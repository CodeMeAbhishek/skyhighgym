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
Gates: `SMS_LIVE` + `SMS_TEST_PHONES` (empty + False = no member SMS). A gated-off SMS is logged `skipped` and never retried — turning SMS on does not send past actions.
Gateway: TextBee queue on Render Key Value (Upstash removed 2026-12-10) + phone recovery poll; details in the runbook § Redis.

### What members receive (as of 2026-12-10)

Templates: `_TEMPLATES` in `member_sms.py`. Plain text only — no invoice link (share-link feature removed, migration `0089_remove_invoice_share_token`).

| SMS (`kind`) | When | Trigger |
|---|---|---|
| New joining payment (`new`) | Right after the first invoice | `member_create` |
| Thank you (`thank_you`) | New joining only, after the payment SMS | `notify_after_sale` |
| Renewal payment (`renew`) | Right after a renewal invoice | renewal view |
| Upgrade payment (`upgrade`) | Right after an upgrade invoice | upgrade view |
| Balance payment (`balance`) | When pending dues are collected | pay-balance view |
| Renewal reminder (`due`) | 09:00 IST, 15 / 7 / 1 days before `end_date` (3 SMS) | `run_due_sms` via pg_cron |
| Birthday (`birthday`) | 09:00 IST on DOB, once a year | `run_birthday_sms` via pg_cron |

- Payment SMS carry amount, plan, duration, start and end dates. From 2026-12-12 a new end date is one day before the same date next period (see `docs/MEMBERSHIP_END_DATE.md`); SMS shows the stored end date.
- Due reminders key on the old membership's `end_date`, so a member who already renewed can still get them ("Ignore if done").
- No SMS for add-on days, freeze, transfer, or the expiry day itself.
- Each SMS is sent once (`MemberSmsLog` dedupe on member + kind + `ref_key`).
- Gate off = `skipped`, never sent later.

Client explanation (plain words):

> Our software automatically messages your members from the gym phone's SIM. After a new joining, renewal, upgrade or balance payment, the member immediately gets an SMS confirming the amount, plan and dates; new members also get a thank-you message. Renewal reminders go 15, 7 and 1 day before the membership ends, at 9 AM. Birthday wishes go at 9 AM on the birthday. Switch SMS on/off in Configuration (Allow SMS) and choose events in Gym Details. While SMS is off nothing is sent, and turning it on does not send old messages. Keep the gateway phone on, online and charged.

Hinglish:

> Software apne aap gym ke phone ke SIM se member ko SMS bhejta hai. New joining, renewal, upgrade ya balance payment lene par member ko turant payment ka SMS jaata hai (amount, plan aur dates ke saath), aur naye member ko thank-you SMS bhi. Membership khatam hone se 15 din, 7 din aur 1 din pehle subah 9 baje renewal reminder jaata hai, aur birthday par subah 9 baje wish. SMS on/off Configuration mein hai. Jab tak off hai, koi SMS nahi jaata, aur on karne par purane SMS nahi jaate. SMS wala phone hamesha on, internet par aur charge rakhein.

## Email

- Member HTML: `send_member_notify_email` (`member_email.py`) + Resend via `mail.py`
- Same sale/due/birthday/owner-digest entry points as above
- Owner login: `members/signals.py` + `owner_login_email_allowed()`

## Punches

```
eSSL → adms.skyhighgym.fitness (Worker) → /iclock/* → adms_views → ingest_punch
```

PIN resolve: mapping → `client_id` → phone. Models: `AttendanceIngestEvent`, `PunchLog`, `AttendanceRecord`. Fly pull removed.
