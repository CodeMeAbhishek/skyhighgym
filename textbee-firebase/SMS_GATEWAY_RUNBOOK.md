# Sky High SMS gateway runbook

Self-host TextBee API at **https://sms.skyhighgym.fitness** (Cloudflare → Render `skyhigh-textbee-api`).  
SHG day-to-day UI: **Setting → SMS settings** (`/members/sms-settings/`). No TextBee web dashboard required.

## Status (bootstrap)

| Item | Value |
|------|--------|
| Custom domain | `sms.skyhighgym.fitness` CNAME → `skyhigh-textbee-api.onrender.com` (proxied) |
| Health | `GET /api/v1/health` → mongo/redis ok |
| TextBee account | `macwinproductions@gmail.com` (developer; not gym owner inbox) |
| API key | stored in local SHG `.env` as `TEXTBEE_API_KEY` (+ agent store) |
| Email verified | set via Mongo `emailVerifiedAt` (send-mail path was slow/unreliable) |

## Render (other Gmail account)

MCP only sees alphapeakmode — update these on the TextBee API service manually:

- `API_PUBLIC_URL=https://sms.skyhighgym.fitness`
- `FRONTEND_URL=https://sms.skyhighgym.fitness`
- `APP_PUBLIC_URL=https://sms.skyhighgym.fitness`
- `DEVICE_LINKS_ENABLED=true`
- Turnstile test secret if you keep always-pass for register/login

Optional: add custom domain `sms.skyhighgym.fitness` in Render (Cloudflare already proxies; health already works).

## SHG env (alphapeakmode / local)

```env
TEXTBEE_BASE_URL=https://sms.skyhighgym.fitness
TEXTBEE_API_KEY=txb_…
TEXTBEE_EMAIL=macwinproductions@gmail.com
TEXTBEE_PASSWORD=…   # only for pairing-code approve in SMS settings
# TEXTBEE_DEVICE_ID=   # set after first phone if you want a fixed device
SMS_LIVE=False         # keep False until ready; Config Allow SMS still required
```

Do **not** commit these. Put the same `TEXTBEE_*` on SHG Render when cutting over production sends.

## Pair Android phone

1. Build/install APK from `textbee-selfhost/android` with API host `https://sms.skyhighgym.fitness`.
2. Firebase `google-services.json` must match project `skyhigh-textbee` / `com.vernu.sms`.
3. Preferred: paste `TEXTBEE_API_KEY` into the app → open SMS settings → confirm phone appears.
4. Or: phone shows a pairing code → SMS settings → Approve link (needs `TEXTBEE_EMAIL` + `TEXTBEE_PASSWORD`).

## Expiry SMS schedule (web app)

Primary runner is **not** desk login / EXE startup.

- Endpoint: `POST /members/internal/cron/<CRON_SECRET_TOKEN>/expiry-reminders/`
- Sends due SMS at **15 / 7 / 1** days before end date + birthday SMS
- Supabase pg_cron job `shg-expiry-reminders`: `30 3 * * *` UTC (= **09:00 IST**)
- Job is **paused (`active=false`)** until SHG code with this route is deployed; then `SELECT cron.alter_job(2, active := true);`
- Render env: set `TEXTBEE_BASE_URL` + self-host key (saved for next deploy; do not leave empty → falls back to textbee.dev)

## Turn on member SMS (ops)

1. Configuration → **Allow SMS**
2. Gym Details → notify events you want (incl. membership expiry)
3. Keep `SMS_LIVE=False` + empty `SMS_TEST_PHONES` until you intentionally go live
4. Never use owner phones as test recipients during agent/tests

## Safety

- Tests clear TextBee keys and force `SMS_LIVE=False`
- SMS settings page does not send SMS
- Masters stay on Configuration; events stay on Gym Details
