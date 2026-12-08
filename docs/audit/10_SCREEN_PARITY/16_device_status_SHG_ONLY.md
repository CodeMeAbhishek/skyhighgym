# Header device status — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Explored | 2026-11-27 |
| Side | **SHG only** |
| Evidence | `context_processors.header_profile`, `Device.last_seen_at`, header markup in `templates/base.html` |

## Note (2026-12-08)

Fly punch-pull (`punch_pull.py`, `pull_fly_punches`) was **removed**. Devices push via Cloudflare ADMS. Header status uses `Device.last_seen_at` from ingest / ADMS traffic only.

## Historical (2026-11-27 Fly-era notes)

- Online iff `last_seen_at` within 15 minutes.
- Old puller/`fly_punch_sync` cache labels are obsolete.
