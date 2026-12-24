# TextBee self-host — env & Firebase checklist

Firebase project **Sky High TextBee** (`skyhigh-textbee`) under `macwinproductions@gmail.com`.

Android app: package `com.vernu.sms` (App ID `1:163435837453:android:c1db4c3ddd37b0ea11fd44`).

Cloud Messaging: `fcm.googleapis.com` enabled on the project.

## Local artifacts (do not commit)

| File | Use |
|------|-----|
| `service-account.json` | Firebase Admin SDK private key |
| `.env.firebase.local` | Same fields split into TextBee `FIREBASE_*` (run `fill-firebase-env.ps1`) |
| `google-services.json` | Put at `android/app/src/prod/google-services.json` when building the APK |

## TextBee API Render env (Abhishek's workspace)

Paste from `.env.firebase.local` (names match [textbee `api/.env.example`](https://github.com/textbee/textbee/blob/main/api/.env.example)):

```
FIREBASE_PROJECT_ID=
FIREBASE_PRIVATE_KEY_ID=
FIREBASE_PRIVATE_KEY=
FIREBASE_CLIENT_EMAIL=
FIREBASE_CLIENT_ID=
FIREBASE_CLIENT_C509_CERT_URL=
```

Note: TextBee’s key is spelled `FIREBASE_CLIENT_C509_CERT_URL` (maps from JSON `client_x509_cert_url`).

### Wired already (local `textbee-selfhost/api/.env`)

| Variable | Status |
|----------|--------|
| `FIREBASE_*` | Filled from `skyhigh-textbee` service account |
| `MAIL_*` / `ADMIN_EMAIL` | Resend SMTP (`smtp.resend.com`) using SHG `RESEND_*` / `ADMIN_EMAIL` |
| `JWT_SECRET` | Generated |
| `REDIS_URL` | Render Key Value (internal `redis://red-dcd3s7k0916s73b9dfo0:6379`, same workspace as the API). Upstash deleted 2026-12-10 — see `SMS_GATEWAY_RUNBOOK.md` § Redis |
| `USE_SMS_QUEUE` | `true` |
| `MONGO_URI` | **Docker** `skyhigh-textbee-mongo` on `127.0.0.1:27017` (user `textbeeAdmin`) — ping OK |
| `FRONTEND_URL` / `API_PUBLIC_URL` | `https://sms.skyhighgym.fitness` (Cloudflare CNAME live; confirm on Abhishek's Render workspace) |

The alphapeakmode Key Value **`skyhigh-textbee-redis`** (`red-dcbnrdm8bjmc739ostag`) is unused — a Key Value's internal URL only works inside its own workspace. Safe to delete.

**Cloud caveat:** Docker Mongo is local-only. When TextBee API runs on Abhishek's Render workspace, swap `MONGO_URI` to Atlas M0 (or any public Mongo).

## Phase 2 — done / remaining

1. [x] Deploy TextBee API on Abhishek's Render workspace (`skyhigh-textbee-api.onrender.com`).
2. [x] Cloudflare CNAME `sms.skyhighgym.fitness` → that hostname.
3. [x] SHG `TEXTBEE_BASE_URL` + API key; SMS settings UI; phone paired; gateway SMS OK (2026-12-08).
4. [ ] Confirm TextBee Render `API_PUBLIC_URL` / `FRONTEND_URL` / `APP_PUBLIC_URL` on other-account dashboard if not already.
5. [x] APK installed + paired. Render `SMS_LIVE=True` as of 2026-12-22; empty `SMS_TEST_PHONES`. Payment SMS and the Need follow-up button still follow Config Allow SMS. Automatic follow-up SMS ignores Allow SMS (2026-12-24). Tests force `SMS_LIVE=False`.
6. [x] Production lock (2026-12-22): Swagger off, public registration off, Cloudflare WAF on `sms.` for `/` and signup POSTs. Pairing still uses email/password login. `TEXTBEE_LOGIN_BYPASS_SECRET` is set on TextBee API and SHG; production Turnstile is the real widget secret, not the `1x0000…AA` test key.

## Console links

- Project: https://console.firebase.google.com/project/skyhigh-textbee/overview
- Cloud Messaging: https://console.firebase.google.com/project/skyhigh-textbee/settings/cloudmessaging
- Service accounts: https://console.firebase.google.com/project/skyhigh-textbee/settings/serviceaccounts/adminsdk
