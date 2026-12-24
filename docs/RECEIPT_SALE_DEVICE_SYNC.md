# Receipt Save ↔ door sync (2026-12-15)

## Problem

Desk “creating new receipts” felt stuck because the sale request did two expensive things inline:

1. **Cloudinary USERPIC** download + queue on create / renew / upgrade (`sync_member_reader_after_sale`).
2. **Gunicorn `--workers 1`** — ADMS `getrequest` polls and receipt POSTs shared one worker, so the whole app felt laggy.

ADMS / Cloudflare punch path was not the bug; it just contended for the same worker.

## Fix (live `d2c933d` + dashboard startCommand)

| Change | Where |
|--------|--------|
| Durable outbox `PendingSaleDeviceSync` (migration `0093`) | `members/models.py` |
| `schedule_reader_sync_after_sale` → `on_commit` process | `members/utils/device_access.py` |
| Sale ENROLL with `include_userpic=False` | same; USERINFO + BIODATA only |
| Wire create / renew / upgrade | `member_create.py`, `views.py` renew + upgrade |
| Hourly cron retries pending rows; reconcile covers zero-reader actives | `cron_block_expired` + `reconcile_device_access` |
| Gunicorn `--workers 2` | `render.yaml` **and** Render dashboard Start Command (yaml alone does not override an existing service) |

SMS / email still use `schedule_notify_after_sale` (unchanged). Collect dues does **not** go through this outbox (balance payment only).

## What still queues USERPIC

- Member Biometric → Push / Restore paths that pass `include_userpic=True` (default).
- Mobile member-photo app portrait push (separate from sale Save).

## Live verify (Nayan Gupta pk 1318, 2026-12-15)

- Renew Monthly Cash ₹3000 → invoice `SHGF/2026-27/368` in **~2.9s** POST→redirect.
- `PendingSaleDeviceSync` id=1 `renewal` → **done** (~0.3s process).
- Both readers ACK’d USERINFO + BIODATA (no USERPIC on that sale).
- Block / Unblock still ACK on Main + Second Entrance after workers=2 cutover.

## Ops notes

- Open queue check: `PENDING`/`SENT` should be ~0 when readers are online.
- If Start Command still shows `--workers 1`, edit Settings → Deploy on Render; `WEB_CONCURRENCY` alone is ignored when `--workers` is hardcoded.
- Never live-notify owners/members during agent tests (`no-owner-notify-in-tests`).
