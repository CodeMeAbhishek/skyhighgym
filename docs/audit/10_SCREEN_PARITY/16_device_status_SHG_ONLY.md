# Header device status — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Explored | 2026-11-27 |
| Side | **SHG only** |
| Evidence | `context_processors.header_profile`, `Device.last_seen_at`, `punch_pull.py`, header markup in `templates/base.html` |

## Current behaviour (before fix)

- Header rows from active `Device` (max 4), roles P/S/T/Q by order.
- **Online** iff `last_seen_at` within 15 minutes.
- `last_seen_at` updates only on **punch ingest** (`upsert_device_from_sn`), not on Fly heartbeat / empty pull.
- Puller can be `ConnectionError` while Fly ADMS still serves `getrequest` for the SN.

## Signals available locally

| Signal | Source |
|--------|--------|
| Punch activity | `Device.last_seen_at` |
| Fly pull reachability | puller loop (not previously exposed to UI) |
| ADMS heartbeat | on Fly only — **no** `/gym/devices` API (404) |

## SHG behaviour (implemented 2026-11-27)

- Puller writes `fly_punch_sync` cache on success/fail; clears header cache.
- Labels: **Device Online** (punch within 15m) · **No recent punch** (sync OK / unknown, quiet) · **Sync unreachable** (pull failing).
- Verified: quiet + sync OK → `No recent punch (P)` · `Last punch · …` (no `Device Offline`).
