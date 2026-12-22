# TextBee → Render deploy (Abhishek's workspace)

**Already done locally:** Firebase, Redis (now Render Key Value — see `SMS_GATEWAY_RUNBOOK.md` § Redis), Atlas Mongo (claimed), Resend mail, filled envs in `textbee-selfhost/`.

**You do:** deploy on Abhishek's Render workspace → paste both URLs here → we add `sms.skyhighgym.fitness`.

Do **not** put this on alphapeakmode / `skyhigh-gym`.

---

## A. Put the code on GitHub

1. Create a **private** repo on the GitHub linked to Abhishek's Render workspace.
2. Push folder `c:\Clients\skyhighgym\textbee-selfhost` (or fork [textbee/textbee](https://github.com/textbee/textbee) and copy our `.env` values).

Do **not** commit `.env` files. Keep secrets in Render Environment only.

Quick push example (from PowerShell):

```powershell
cd c:\Clients\skyhighgym\textbee-selfhost
git init
git add .
# ensure .env is ignored — TextBee repos usually ignore .env already
git status   # confirm api/.env and web/.env are NOT listed
git commit -m "Sky High TextBee self-host"
# create empty private repo on GitHub, then:
git branch -M main
git remote add origin https://github.com/<YOU>/<REPO>.git
git push -u origin main
```

---

## B. Render service 1 — API

Dashboard → **New** → **Web Service** → that repo.

| Setting | Value |
|---------|--------|
| Name | `skyhigh-textbee-api` |
| Region | **Singapore** |
| Root Directory | `api` |
| Runtime | **Docker** |
| Instance | Free (or Starter if free Docker is limited) |

Leave start/build empty (Dockerfile handles it).

### API environment variables

Open `textbee-selfhost\api\.env` on your PC and paste these into Render (all of them that are filled):

**Must have**

- `MONGO_URI`
- `REDIS_URL`
- `USE_SMS_QUEUE` = `true`
- `JWT_SECRET`
- `FIREBASE_PROJECT_ID`
- `FIREBASE_PRIVATE_KEY_ID`
- `FIREBASE_PRIVATE_KEY` (keep the `\n` escapes / quotes as in the file)
- `FIREBASE_CLIENT_EMAIL`
- `FIREBASE_CLIENT_ID`
- `FIREBASE_CLIENT_C509_CERT_URL`
- `MAIL_HOST` / `MAIL_PORT` / `MAIL_USER` / `MAIL_PASS` / `MAIL_FROM` / `MAIL_REPLY_TO`
- `ADMIN_EMAIL`

**URLs — custom domain (current)**

Cloudflare CNAME `sms.skyhighgym.fitness` → `skyhigh-textbee-api.onrender.com` is live (proxied). Health already answers on the custom host.

On the TextBee API Render service set:

- `API_PUBLIC_URL` = `https://sms.skyhighgym.fitness`
- `FRONTEND_URL` = `https://sms.skyhighgym.fitness` (API-only; no separate web service)
- `APP_PUBLIC_URL` = `https://sms.skyhighgym.fitness`

Optional: also add the custom domain in the Render dashboard. SHG uses Setting → SMS settings instead of a TextBee web UI.

**Optional but useful**

- `DEVICE_LINKS_ENABLED` = `true`
- `DEVICE_LINKS_IN_DASHBOARD` = `true`
- `TRUSTED_PROXY` = `cloudflare`
- Leave `SWAGGER_ENABLED` and `REGISTRATION_ENABLED` unset (production defaults off)
- `CLOUDFLARE_TURNSTILE_SECRET_KEY` = real widget secret, never the `1x0000…AA` test key
- `TEXTBEE_LOGIN_BYPASS_SECRET` = same ≥32 char secret as SHG Render `TEXTBEE_LOGIN_BYPASS_SECRET`

**PORT:** Render injects `PORT`. Don’t hardcode unless the deploy fails; if it fails on bind, set `PORT` to whatever Render documents for that service.

Deploy → wait for green. Smoke-check: open  
`https://skyhigh-textbee-api.onrender.com/api/v1`  
(free tier sleeps when idle).

---

## C. Render service 2 — Web dashboard

**New** → **Web Service** → same repo.

| Setting | Value |
|---------|--------|
| Name | `skyhigh-textbee-web` |
| Region | **Singapore** |
| Root Directory | `web` |
| Runtime | **Docker** |

### Web environment variables

From `textbee-selfhost\web\.env`:

- `NEXT_PUBLIC_SITE_URL` = `https://skyhigh-textbee-web.onrender.com`
- `NEXT_PUBLIC_API_BASE_URL` = `https://skyhigh-textbee-api.onrender.com/api/v1`
- `NEXTAUTH_URL` = `https://skyhigh-textbee-web.onrender.com`
- `NEXTAUTH_SECRET`
- `MAIL_HOST` / `MAIL_PORT` / `MAIL_USER` / `MAIL_PASS` / `MAIL_FROM` / `MAIL_REPLY_TO`

`NEXT_PUBLIC_*` are baked at **build** time. If you change them later: **Clear build cache → Manual Deploy**.

---

## D. After API + DNS are live

1. Use the existing gym TextBee account. Do **not** open public registration; production signup is closed.
2. Point SHG `TEXTBEE_BASE_URL` + `TEXTBEE_API_KEY` at `https://sms.skyhighgym.fitness`.
3. Pair Android APK; manage phones from SHG **SMS settings** (see `SMS_GATEWAY_RUNBOOK.md`).
4. Skip the separate Render web service unless you want the upstream TextBee dashboard.

```text
API: https://sms.skyhighgym.fitness
Onrender: https://skyhigh-textbee-api.onrender.com
```

---

## E. Checklist

- [x] Redis: Render Key Value in the API's workspace (Upstash removed 2026-12-10)
- [x] Atlas Mongo claimed (password required; `0.0.0.0/0` OK for Render)
- [x] Firebase + `google-services.json`
- [x] Private GitHub repo with TextBee code (no `.env` committed)
- [x] Render API Docker service + env
- [x] Cloudflare `sms.skyhighgym.fitness`
- [ ] Update Render `API_PUBLIC_URL` / `FRONTEND_URL` / `APP_PUBLIC_URL` to custom domain (Abhishek's Render dashboard)
- [ ] Android APK installed + phone listed on SMS settings
- [ ] Skip Render Web unless you explicitly want the dashboard

---

## Common failures

| Symptom | Fix |
|---------|-----|
| API can’t reach Mongo | Atlas Network Access allows `0.0.0.0/0` (or Render IPs); `MONGO_URI` correct |
| Queue / Redis errors | `REDIS_URL` = Key Value **internal** URL from the same workspace; `USE_SMS_QUEUE=true`; keep the Bull polling env defaults |
| Web calls wrong API | Fix `NEXT_PUBLIC_API_BASE_URL` → clear cache → redeploy web |
| Email verify fails | Resend `MAIL_*` + verified `skyhighgym.fitness` From |
| Free service “down” | Cold start — hit the URL once and wait ~30–60s |
