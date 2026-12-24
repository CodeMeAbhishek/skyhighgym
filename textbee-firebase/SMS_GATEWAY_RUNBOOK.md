# Sky High SMS gateway runbook

Self-host TextBee API at **https://sms.skyhighgym.fitness** (Cloudflare → Render `skyhigh-textbee-api`).  
SHG day-to-day UI: **Setting → SMS settings** (`/members/sms-settings/`). No TextBee web dashboard required.

## Production lock (2026-12-22)

This is a private gym gateway, not a public TextBee product.

- Swagger / OpenAPI at `/` is **off** in production (`SWAGGER_ENABLED` unset). Cloudflare WAF also blocks `/` and Swagger assets on `sms.skyhighgym.fitness`.
- Public signup is **off** (`REGISTRATION_ENABLED` unset). `POST /api/v1/auth/register` and Google account creation return 403. WAF also blocks those POSTs on the custom host.
- Keep open: `/api/v1/health`, `/api/v1/gateway/*`, `/api/v1/auth/login`, password reset, `/api/v1/auth/device-links*`.
- Login / password-reset are throttled to 10 / 5 requests per minute per IP. Gateway phone traffic stays on the existing 500/min cap.
- Do **not** put Cloudflare Access in front of the whole `sms.` host — the Android phone cannot complete a browser challenge.
- Production must **not** use Cloudflare Turnstile test keys (`1x0000…AA`). Pairing login from SHG uses `TEXTBEE_LOGIN_BYPASS_SECRET` (≥32 chars) on both TextBee and SHG, header `x-textbee-login-bypass`. Dummy Turnstile tokens are rejected after the 2026-12-22 secret swap.

## Status (2026-12-18)

| Item | Value |
|------|--------|
| Custom domain | `sms.skyhighgym.fitness` CNAME → `skyhigh-textbee-api.onrender.com` (proxied) |
| Health | `GET /api/v1/health` → mongo/redis ok |
| Phone | Gym F15 `SM-E156B` named **Gym SMS phone**; device id `6b25555ef051df4a8ebc25c8` |
| TextBee account | `skyhigh.gymfitness@gmail.com` |
| API key | SHG `.env` / Render `TEXTBEE_API_KEY` (do not commit) |

## Render (TextBee API — Abhishek's workspace)

The API lives on Abhishek's Render workspace, not alphapeakmode / `skyhigh-gym`. Confirm on `skyhigh-textbee-api`:

- `API_PUBLIC_URL` / `FRONTEND_URL` / `APP_PUBLIC_URL` = `https://sms.skyhighgym.fitness`
- `DEVICE_LINKS_ENABLED=true`
- `REDIS_URL=redis://red-dcd3s7k0916s73b9dfo0:6379` — Render Key Value (free) in the **same** workspace; internal URL only
- `USE_SMS_QUEUE=true`, `RECOVERY_POLL_ENABLED=true`

## Redis (2026-12-10)

Upstash was removed: Bull's default idle polling (every few seconds × 3 queues) used ~260k commands/day and hit the 500k free cap → "Failed to add SMS to queue". Repo `CodeMeAbhishek/skyhigh-textbee` commit `c9358d6` slows polling in `api/src/app.module.ts` (env-tunable):

| Env | Default |
|-----|---------|
| `BULL_DRAIN_DELAY_SEC` | 300 |
| `BULL_GUARD_INTERVAL_MS` | 60000 |
| `BULL_STALLED_INTERVAL_MS` | 300000 |
| `BULL_RETRY_PROCESS_DELAY_MS` | 30000 |

New jobs still run immediately (Bull wakes on add). Free Key Value has no persistence; SMS rows are saved in Mongo first, and recovery lets the phone claim anything still waiting after 30 min (72 h window, 3 tries).

## What members receive

See `docs/WORKFLOWS_SMS_EMAIL_PUNCH.md` § What members receive (SMS kinds, timings, client wording). Payment SMS include a public invoice PDF link.

## Allow SMS

Payment, thank-you, new-join, invoice SMS, and a reminder sent by hand from Need follow-up follow Config **Allow SMS**. When it is off they are **skipped** (`sms_gate_off`), not queued. Turning Allow SMS on later does not send them.

Birthday wishes, due reminders, and the automatic attendance follow-up SMS **always send** (SMS still needs `SMS_LIVE` and a working gateway phone). Due and birthday member email also always send. Welcome / payment email still follow Allow Email.

As of 2026-12-24 evening, Render `SMS_LIVE=True` and Config Allow SMS is off. Allow Email is still off. Local samples and tests keep `SMS_LIVE=False`.

## Phone (gym F15) settings

TextBee → Battery **Allow / Unrestricted**, **Autostart** on, lock in recents. Otherwise FCM pushes wait until the app wakes (2026-12-10 test: dispatched 06:03 UTC, delivered 06:09).

## SHG env (alphapeakmode / local)

```env
TEXTBEE_BASE_URL=https://sms.skyhighgym.fitness
TEXTBEE_API_KEY=txb_…
TEXTBEE_EMAIL=skyhigh.gymfitness@gmail.com
TEXTBEE_PASSWORD=…   # only for pairing-code approve in SMS settings
TEXTBEE_LOGIN_BYPASS_SECRET=…  # same value as TextBee API; pairing login skips Turnstile
TEXTBEE_DEVICE_ID=6b25555ef051df4a8ebc25c8
SMS_LIVE=False
SMS_TEST_PHONES=
```

Do **not** commit secrets. Same keys on SHG Render web service, except production Render `SMS_LIVE=True`. Keep local `SMS_LIVE=False`.

## Pair Android phone

1. APK: `textbee-selfhost/android/.../app-prod-direct-debug.apk` (API host `https://sms.skyhighgym.fitness`).
2. Firebase `google-services.json` → project `skyhigh-textbee` / `com.vernu.sms`.
3. Paste `TEXTBEE_API_KEY` into the app → SMS settings → confirm phone.
4. Or: pairing code → SMS settings → Approve link (`TEXTBEE_EMAIL` + `TEXTBEE_PASSWORD`).

## Expiry SMS schedule (web app)

Primary runner is **not** desk login / EXE.

- Clocks SSOT: `members/utils/notify_schedule.py` (`BIRTHDAY_SMS_HOUR_IST` default 0, `DUE_SMS_HOUR_IST` default 9). Apply with `manage.py sync_notify_cron`.
- Due endpoint: `POST /members/internal/cron/<CRON_SECRET_TOKEN>/expiry-reminders/` — `run_expiry_reminders_job()` due SMS **15/7/1**, 7-day member emails, owner digest. Does **not** send birthday.
- Birthday endpoint: `POST /members/internal/cron/<CRON_SECRET_TOKEN>/birthday-wishes/` — `run_birthday_sms()` only
- pg_cron `shg-expiry-reminders`: derived UTC for 09:00 IST (`30 3 * * *` at default)
- pg_cron `shg-birthday-wishes`: derived UTC for 00:00 IST (`30 18 * * *` at default)
- timeout_milliseconds=120000
- Web login does **not** run desk WhatsApp/SMS dailies (`IS_ON_RENDER`)
- Smoke via `skyhigh-gym.onrender.com` (Cloudflare may **1010** non-browser hits on `app.skyhighgym.fitness`)

## Turn on member SMS (ops go-live)

1. Configuration → **Allow SMS** (payments / thank-you / Need follow-up button; birthday, due, and automatic follow-up SMS do not wait on this)
2. Gym Details → notify events for payment / welcome email and SMS
3. Set Render `SMS_LIVE=True` (leave `SMS_TEST_PHONES` empty for all members)
4. Redeploy SHG web so env applies
5. Never use owner phones as agent/test recipients

Payment confirmation SMS (`new` / `renew` / `upgrade` / `balance`) include
`Invoice: https://invoice.skyhighgym.fitness/i/<token>/` (~7 days, no login).
Ops: Cloudflare CNAME `invoice` → Render web; Render custom domain; env
`INVOICE_SHARE_BASE_URL=https://invoice.skyhighgym.fitness`, `INVOICE_SHARE_DAYS`.
On that host, `/` is a bland 404 (not staff login).

## Safety

- Tests clear TextBee keys and force `SMS_LIVE=False`
- SMS settings page does not send marketing SMS
- Masters on Configuration; events on Gym Details
