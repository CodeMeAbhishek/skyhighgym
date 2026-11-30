# Skyhigh Gym — Claude Code Rules

## Project
Django gym management system. Dual deploy:
- **Desk EXE** — PyInstaller, local SQLite, Windows offline
- **Web (Render)** — Gunicorn + Supabase Postgres, live at `https://app.skyhighgym.fitness`

## Stack
- Django 5.0 / Python 3.11
- Postgres (Supabase, Transaction Pooler port 6543 for IPv4)
- WhiteNoise for static, Resend for transactional email
- Cloudflare (DNS, WAF, Workers) in front of Render
- eSSL X2008 biometric terminal → Cloudflare Worker → Render → Supabase

## Key apps
| App | Purpose |
|-----|---------|
| `members` | Members, memberships, attendance, punch ingest |
| `crm` | Enquiries, follow-ups |
| `classes` | Group classes, schedules |
| `gym_manager` | Settings, URLs, WSGI |

## Domain layout
| Domain | Points to |
|--------|-----------|
| `app.skyhighgym.fitness` | Render web service (Django) |
| `adms.skyhighgym.fitness` | Cloudflare Worker `adms-proxy` → Render |
| `skyhighgym.fitness` / `www` | (future) Vercel marketing site |

## Biometric pipeline
```
eSSL X2008 → HTTP POST → adms.skyhighgym.fitness
  → Cloudflare Worker (adms-proxy, proxies HTTP→HTTPS)
  → Render Django /iclock/cdata.aspx
  → members/adms_views.py:adms_punch()
  → ingest_punch() → AttendanceIngestEvent + PunchLog + AttendanceRecord
```
- Device SN: `NCD8250200425`, polls every 30s via `getrequest.aspx`
- ATTLOG format: `PIN\tDateTime\tStatus\tVerify\tWorkCode\tReserved`
- No auth token needed from device — SN passed as query param
- Fly.io is **decommissioned**; ignore `Fly punch pull failed 401` startup noise

## Render env vars (critical)
| Var | Notes |
|-----|-------|
| `DATABASE_URL` | Supabase Transaction Pooler (port 6543) |
| `PUNCH_WEBHOOK_TOKEN` | Token for `/webhooks/punch/` JSON endpoint (not ADMS) |
| `CSRF_TRUSTED_ORIGINS` | `https://app.skyhighgym.fitness` |
| `SECRET_KEY` | Set a fixed value — auto-generated doesn't survive redeploys |
| `RENDER_EXTERNAL_HOSTNAME` | Auto-set by Render |

## Django settings behaviour
- `IS_ON_RENDER = bool(os.environ.get('RENDER_EXTERNAL_HOSTNAME'))`
- `ALLOWED_HOSTS = ['*']` on Render (Cloudflare filters; safe)
- `SECURE_SSL_REDIRECT = False` on Render (Cloudflare terminates SSL)
- `CSRF_TRUSTED_ORIGINS` read from env var

## Dev rules
- TDD: failing test first, then code, run after every change
- Checkpoint commit before any refactor touching > 3 files
- No verbose logs on Render — 512 MB RAM free tier, only log errors
- EXE build: `requirements-exe.txt` only, never mix with `requirements-web.txt`
- Never commit `.env`, `db.sqlite3`, or secrets

## UI / UX rules (always apply)
When implementing or redesigning any UI (templates, CSS, page layouts, empty states, forms):
1. Load and follow `.claude/skills/ui-ux-pro-max/SKILL.md`
2. Run `python .claude/skills/ui-ux-pro-max/scripts/search.py "<query>" --design-system -p "Sky High Gym"` before building new surfaces
3. Apply recommendations **inside the existing SHG Bootstrap shell** (`templates/base.html` CSS variables) — do not introduce a conflicting brand theme (purple-on-white, warm cream+terracotta, or dark-mode-by-default)
4. Prefer search-first hubs, clear empty/no-result copy, visible focus states, `prefers-reduced-motion` respect

## Screen parity rules (GymOWl vs SHG — always apply)
For each screen, finish **one side completely** before touching the other:
1. **GymOWl ONLY** — inventory features, buttons, flows. Don't touch SHG yet.
2. **SHG ONLY** — same inventory on our equivalent (or mark MISSING).
3. **Gap note** — write `docs/audit/10_SCREEN_PARITY/<NN>_<slug>.md` with separate sections, no blended bullets.
4. **Implement SHG only** — agreed gaps for that screen.
5. **Re-verify** — open both again, walk the matrix, fix/loop, then next screen.

Safety: `https://admin.gymowl.in` and local SHG only. No GymOWl save/delete/SMS/send.

## Docs audit context
Files under `docs/audit/` carry the full gym management audit — reference them for feature decisions.

## Pending / known issues
- `members` app has unmigrated model changes — run `makemigrations` before next schema change
- `Fly punch pull failed 401` on startup — harmless, Fly is decommissioned; remove the management command from startup sequence when time permits
- `SECRET_KEY` not fixed — sessions die on redeploy; set a fixed value in Render env
- Django superuser not yet created on live Render deployment
- Supabase DB password should be rotated (was shared in a prior chat session)
