# SHG — Web deploy (Render Free) + desk EXE

> **Live URLs (as of 2026-11-30)**
> - App: `https://app.skyhighgym.fitness` (custom domain on Render)
> - Biometric webhook: `https://adms.skyhighgym.fitness` (Cloudflare Worker)
> - Root domain `skyhighgym.fitness` → reserved for Vercel marketing site (future)


Dual target:

| Target | Runtime | Database | Email |
| --- | --- | --- | --- |
| Desk / offline | Windows EXE (`build_exe.py` / `build_exe_32bit.ps1`) | Local `db.sqlite3` | Gmail SMTP in `.env` |
| Remote web | Render Free + Gunicorn | **Supabase Free** Postgres (`DATABASE_URL`) | Brevo or Resend API key (Render blocks SMTP) |

Keep databases separate. Sync with Excel export ↔ `restore_from_export` (see below).

---

## 1. Repo files for web

| File | Purpose |
| --- | --- |
| `requirements-web.txt` | Linux/Render deps (no PyInstaller / pysqlcipher) |
| `build.sh` | `pip install` → `collectstatic` → `migrate` |
| `Procfile` / `render.yaml` | Start command + optional Blueprint |
| `runtime.txt` | Python 3.11 |
| `/healthz` | Keep-alive / health check (not `/robots.txt`) |

EXE builds still use `requirements-exe.txt` only.

---

## 2. Supabase (database)

1. Create a free project at [supabase.com](https://supabase.com).
2. **Project Settings → Database → Connect** → copy the **Session pooler** connection string (IPv4-friendly for Render).
3. Replace `[YOUR-PASSWORD]` (URL-encode special characters).
4. Example shape:

```text
postgresql://postgres.xxxx:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
```

5. Free tier: ~500 MB DB (enough for this gym). Projects **pause after ~1 week inactivity** — use the keep-alive ping so the app (and DB) stay warm.

---

## 3. Render (web app)

1. Push this repo to GitHub (do **not** commit `.env` or `db.sqlite3`).
2. [Render Dashboard](https://dashboard.render.com) → **New → Web Service** (or Blueprint via `render.yaml`).
3. Connect the GitHub repo.
4. Settings:
   - **Runtime:** Python
   - **Plan:** Free
   - **Build command:** `chmod +x build.sh && ./build.sh`
   - **Start command:** `gunicorn gym_manager.wsgi:application`
   - **Health check path:** `/healthz`
5. Environment variables (mirror `env.sample`):

| Key | Value |
| --- | --- |
| `DEBUG` | `False` |
| `SECRET_KEY` | long random string |
| `DATABASE_URL` | Supabase pooler URI |
| `DATABASE_SSL_REQUIRE` | `True` |
| Brand / Cloudinary / Groq / `EXCEL_PASSWORD` | same as desk `.env` |
| `EMAIL_*` / `CLIENT_EMAIL_*` | optional on web (desk EXE SMTP only) |
| `BREVO_API_KEY` or `RESEND_API_KEY` | **Required** for all web email — OTP, invoices, plans, bulk BCC (Render Free blocks SMTP) |
| `RESEND_FROM_EMAIL` | e.g. `noreply@mail.skyhighgym.fitness` (must be on a Resend-verified domain) |
| `CLIENT_API_FROM_EMAIL` | optional invoice From; defaults to `RESEND_FROM_EMAIL` |
| `RESEND_WEBHOOK_SECRET` | `whsec_...` for bounce alerts to gym Gmail |
| `PUNCH_WEBHOOK_TOKEN` | Shared secret for `POST /webhooks/punch/` (eSSL ATTLOG ingest) |
| `LOGIN_OTP_VIA_EMAIL` | Auto-enabled when `RESEND_API_KEY` / `BREVO_API_KEY` is set |
| `WEB_CONCURRENCY` | `1` on Free (512 MB) to reduce 502s |
| `DEVELOPER_*` / role emails | as needed |

`RENDER_EXTERNAL_HOSTNAME` is set automatically by Render.

6. Deploy. First build runs migrations.

### Resend (recommended for login OTP on Render)

Render Free blocks Gmail SMTP. Use Resend’s HTTPS API with your Skyhigh domain:

1. Sign up at [resend.com](https://resend.com) → **API Keys** → create key → copy `re_...`.
2. **Domains** → **Add Domain** → enter `mail.skyhighgym.fitness` (subdomain; recommended over bare `skyhighgym.fitness`).
3. In **Namecheap** → Domain List → `skyhighgym.fitness` → **Advanced DNS** → **Add New Record** for each row Resend shows (copy Host / Value exactly; often 2–3 CNAMEs for DKIM + a TXT for SPF). Keep your existing `@` A and `www` CNAME as-is.
4. In Resend, click **Verify**. Wait until status is **Verified** (DNS can take a few minutes).
5. On Render (and in `render.env`), set:

```text
RESEND_API_KEY=re_xxxxxxxx
RESEND_FROM_EMAIL=noreply@mail.skyhighgym.fitness
DEFAULT_FROM_EMAIL=noreply@mail.skyhighgym.fitness
# optional distinct From for invoices (same verified domain):
# CLIENT_API_FROM_EMAIL=invoices@mail.skyhighgym.fitness
# Bounce alerts to gym Gmail (see Webhooks below):
# RESEND_WEBHOOK_SECRET=whsec_xxxxxxxx
```

Do **not** use `@gmail.com` as `RESEND_FROM_EMAIL` — Resend only sends from verified domains.  
Leave Gmail `EMAIL_*` / `CLIENT_EMAIL_*` in place for the desk EXE (local SMTP still works offline).  
On web, invoices/plans/bulk BCC use the same Resend API; **Reply-To** and **CC** use the gym Gmail (`CLIENT_EMAIL_HOST_USER` / `STAFF_EMAIL`) so the gym keeps a copy and members can reply.

5. Redeploy. Login OTP **and** invoice emails go through Resend; free tier ≈ **100/day** and **3,000/month**.

#### Resend webhooks (bounce → gym Gmail)

When a member address bounces, Resend can notify the app, which emails the gym inbox:

1. Resend dashboard → **Webhooks** → **Add Endpoint**
2. URL: `https://skyhighgym.fitness/webhooks/resend/`
3. Events: `email.bounced`, `email.failed`
4. Copy the **Signing Secret** (`whsec_...`) → Render env `RESEND_WEBHOOK_SECRET`
5. Redeploy so the secret is live, then send a test from Resend if available

The gym receives a short alert with To, subject, reg no / type when tagged (invoices and plans). Successful invoices are also **CC’d** to the gym Gmail.

### Keep-alive (optional, recommended)

- Use **one** free web service on this workspace (leave other services suspended).
- [UptimeRobot](https://uptimerobot.com) or [cron-job.org](https://cron-job.org): HTTP GET every **5–10 minutes** to `https://YOUR-SERVICE.onrender.com/healthz`.
- Do **not** ping `/robots.txt` (Render answers it while asleep; app never wakes).
- Workspace limit: **750 free instance hours/month**. One always-on service ≈ full month. Check **Billing → Included Usage**.

---

## 4. Bootstrap data into Supabase

After the first successful deploy:

### Option A — from your PC (recommended)

1. On the desk app, export members → `gym_members_export.xlsx` (password = `EXCEL_PASSWORD`).
2. On your PC, with the **same** `DATABASE_URL` and `EXCEL_PASSWORD` in a temporary `.env` (or exported env vars):

```powershell
cd "C:\Clients\skyhighgym"
# Use a venv that has requirements-web.txt (or at least Django + psycopg2-binary + openpyxl + msoffcrypto)
$env:DATABASE_URL = "postgresql://...supabase..."
$env:EXCEL_PASSWORD = "your_excel_password"
$env:DEBUG = "False"
python manage.py migrate --noinput
python manage.py restore_from_export --path gym_members_export.xlsx --yes --keep-crm
python manage.py setup_users --keep-existing
```

`restore_from_export` **keeps login users** if they already exist in the target DB. Prefer `setup_users --keep-existing` so Admin/Staff usernames and passwords from the desk are not wiped (bare `setup_users` deletes all users and forces first-time setup).

### Option B — empty cloud, create users only

```powershell
$env:DATABASE_URL = "postgresql://..."
python manage.py migrate --noinput
python manage.py setup_users
```

(Empty cloud: omit `--keep-existing` so Admin/Staff get first-time setup.) Then enter members on the web, or restore from Excel later.

### Option C — full desk SQLite → Supabase (preserves all logins)

```powershell
.\scripts\copy_desk_db_to_web.ps1
```

Copies members, payments, CRM, audit logs, and **all users** (Admin/Staff/developer) from local `db.sqlite3`.

---

## 5. Desk ↔ web sync SOP

Databases are **not** live-synced.

1. Decide source of truth for that day (usually **desk** on busy days).
2. Export Excel from the source (`gym_members_export.xlsx`).
3. Import on the other side:

```powershell
python manage.py restore_from_export --path gym_members_export.xlsx --yes
```

4. Warning: restore **wipes member-related data** on the target then reloads from Excel. Logins/roles are preserved when possible. Do not run against a DB you care about without a backup.

Do **not** point the EXE at Supabase in v1 — offline mode would break.

---

## 6. Performance (Phase 0 measure)

After deploy of the prefetch/index work, measure before changing regions or adding cache:

```powershell
# Against Supabase (DATABASE_URL in .env):
py -3 manage.py measure_web_perf --username macwinadmin

# Or briefly on Render env:
# PERF_LOG=True
# Then browse pages; logs show: PERF GET /members/ → 200 | 800ms | 12 SQL
# Turn PERF_LOG off after measuring.
```

Targets on Free + remote Supabase: list pages ideally **&lt; ~20 SQL** and **&lt; ~3s**. Local SQLite will be much faster.

---

## 7. Smoke checklist

- [ ] `https://YOUR-SERVICE.onrender.com/healthz` → `ok`
- [ ] Login / dashboard
- [ ] Members list, attendance, payment
- [ ] Web email (Brevo/Resend) if configured
- [ ] Cloudinary photos
- [ ] Excel export still password-protected
- [ ] After idle without keep-alive: ~1 min cold start
- [ ] EXE still runs offline on SQLite

---

## 8. Troubleshooting

| Issue | Fix |
| --- | --- |
| CSRF / login fail on web | Ensure `DEBUG=False`, `RENDER_EXTERNAL_HOSTNAME` present; set `CSRF_TRUSTED_ORIGINS=https://app.skyhighgym.fitness` in Render env |
| Health check 400 | `ALLOWED_HOSTS=['*']` on Render (Cloudflare is in front); `SECURE_SSL_REDIRECT=False` (Cloudflare terminates SSL) |
| DB connection errors | Use Supabase **pooler** URI; URL-encode password; `DATABASE_SSL_REQUIRE=True` |
| Email / invoice fails with Network unreachable | Set `RESEND_API_KEY` + `RESEND_FROM_EMAIL` (SMTP blocked on Free; invoices use the same API) |
| Want bounce notice in gym Gmail | Set `RESEND_WEBHOOK_SECRET` and Resend webhook to `/webhooks/resend/` (`email.bounced`, `email.failed`) |
| Free hours exhausted | Billing → Included Usage; wait until next month or leave keep-alive off |
| Supabase paused | Open the web app (hits DB) or unpause in Supabase dashboard |
