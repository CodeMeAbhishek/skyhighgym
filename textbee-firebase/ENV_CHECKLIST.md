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

## TextBee API Render env (other Gmail account)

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
| `REDIS_URL` | **Upstash** agent Redis (`rediss://…`) — **claim within 3 days** or it expires: see `CLAIM_UPSTASH.txt` |
| `USE_SMS_QUEUE` | `true` |
| `MONGO_URI` | **Docker** `skyhigh-textbee-mongo` on `127.0.0.1:27017` (user `textbeeAdmin`) — ping OK |
| `FRONTEND_URL` / `API_PUBLIC_URL` | `https://sms.skyhighgym.fitness` (Cloudflare CNAME live; update Render env on other Gmail) |

Also created Render Key Value **`skyhigh-textbee-redis`** (`red-dcbnrdm8bjmc739ostag`, free, Singapore, alphapeakmode) as a same-account backup. Cross-account TextBee API should use the Upstash URL.

**Cloud caveat:** Docker Mongo is local-only. When TextBee API runs on the other Render account, swap `MONGO_URI` to Atlas M0 (or any public Mongo). Redis is already cloud (Upstash) after you claim it.

## Phase 2 — done / remaining

1. [x] Deploy TextBee API on the **other** Render account (`skyhigh-textbee-api.onrender.com`).
2. [x] Cloudflare CNAME `sms.skyhighgym.fitness` → that hostname.
3. [x] SHG local `TEXTBEE_BASE_URL` + new API key; SMS settings UI at `/members/sms-settings/`.
4. [ ] Manually set Render `API_PUBLIC_URL` / `FRONTEND_URL` / `APP_PUBLIC_URL` to the custom domain (other-account dashboard; MCP is alphapeakmode-only).
5. [ ] Install Android APK and pair phone (see `SMS_GATEWAY_RUNBOOK.md`). No live owner/member SMS during verify.

## Console links

- Project: https://console.firebase.google.com/project/skyhigh-textbee/overview
- Cloud Messaging: https://console.firebase.google.com/project/skyhigh-textbee/settings/cloudmessaging
- Service accounts: https://console.firebase.google.com/project/skyhigh-textbee/settings/serviceaccounts/adminsdk
