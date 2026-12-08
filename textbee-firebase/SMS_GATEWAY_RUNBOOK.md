# Sky High SMS gateway runbook

Self-host TextBee API at **https://sms.skyhighgym.fitness** (Cloudflare → Render `skyhigh-textbee-api`).  
SHG day-to-day UI: **Setting → SMS settings** (`/members/sms-settings/`). No TextBee web dashboard required.

## Status (2026-12-08)

| Item | Value |
|------|--------|
| Custom domain | `sms.skyhighgym.fitness` CNAME → `skyhigh-textbee-api.onrender.com` (proxied) |
| Health | `GET /api/v1/health` → mongo/redis ok |
| Phone | Paired Android (“Developer” vivo); gateway SMS received OK |
| SHG gates | `SMS_LIVE=False`, `SMS_TEST_PHONES=` **empty** (off until go-live) |
| TextBee account | `macwinproductions@gmail.com` (developer; not gym owner inbox) |
| API key | SHG `.env` / Render `TEXTBEE_API_KEY` (do not commit) |

## Render (TextBee API — other Gmail account)

MCP only sees alphapeakmode — confirm on the TextBee API service:

- `API_PUBLIC_URL` / `FRONTEND_URL` / `APP_PUBLIC_URL` = `https://sms.skyhighgym.fitness`
- `DEVICE_LINKS_ENABLED=true`

## SHG env (alphapeakmode / local)

```env
TEXTBEE_BASE_URL=https://sms.skyhighgym.fitness
TEXTBEE_API_KEY=txb_…
TEXTBEE_EMAIL=macwinproductions@gmail.com
TEXTBEE_PASSWORD=…   # only for pairing-code approve in SMS settings
TEXTBEE_DEVICE_ID=…  # optional fixed device
SMS_LIVE=False
SMS_TEST_PHONES=
```

Do **not** commit secrets. Same keys on SHG Render web service.

## Pair Android phone

1. APK: `textbee-selfhost/android/.../app-prod-direct-debug.apk` (API host `https://sms.skyhighgym.fitness`).
2. Firebase `google-services.json` → project `skyhigh-textbee` / `com.vernu.sms`.
3. Paste `TEXTBEE_API_KEY` into the app → SMS settings → confirm phone.
4. Or: pairing code → SMS settings → Approve link (`TEXTBEE_EMAIL` + `TEXTBEE_PASSWORD`).

## Expiry SMS schedule (web app)

Primary runner is **not** desk login / EXE.

- Endpoint: `POST /members/internal/cron/<CRON_SECRET_TOKEN>/expiry-reminders/`
- Job: `run_expiry_reminders_job()` — due SMS **15/7/1**, birthday SMS, 7-day member emails, owner digest
- Supabase pg_cron `shg-expiry-reminders`: `30 3 * * *` UTC (= **09:00 IST**), `active=true`, `timeout_milliseconds=120000`
- Web login does **not** run desk WhatsApp/SMS dailies (`IS_ON_RENDER`)
- Smoke via `skyhigh-gym.onrender.com` (Cloudflare may **1010** non-browser hits on `app.skyhighgym.fitness`)

## Turn on member SMS (ops go-live)

1. Configuration → **Allow SMS**
2. Gym Details → notify events (incl. membership expiry)
3. Set Render `SMS_LIVE=True` (leave `SMS_TEST_PHONES` empty for all members)
4. Redeploy SHG web so env applies
5. Never use owner phones as agent/test recipients

Payment confirmation SMS (`new` / `renew` / `upgrade` / `balance`) may include
`Invoice: https://invoice.skyhighgym.fitness/i/<token>/` (~30 days, no login).
Ops: Cloudflare CNAME `invoice` → Render web; Render custom domain; env
`INVOICE_SHARE_BASE_URL=https://invoice.skyhighgym.fitness`, `INVOICE_SHARE_DAYS`.
On that host, `/` is a bland 404 (not staff login).

## Safety

- Tests clear TextBee keys and force `SMS_LIVE=False`
- SMS settings page does not send marketing SMS
- Masters on Configuration; events on Gym Details
