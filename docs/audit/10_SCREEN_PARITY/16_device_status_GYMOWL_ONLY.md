# Header device Online/Offline — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Explored | 2026-11-27 |
| Side | **GymOWl only** — SHG not changed this pass |
| Evidence | REA CDP `127.0.0.1:9222` + authenticated page `fetch` / bundle string search (no save) |

## Data source (observed)

1. Dashboard loads and calls Ziggy route **`dashboard-count`**:
   - `GET /dashboard/counts?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
2. Response JSON includes **`device_status`** (array).
3. Dashboard chunk assigns global:
   - `window.device_status = u.data.device_status`
   - (also `is_owner_role`, `is_anlytics_role`)

### Observed `device_status` item shape

```json
{
  "SerialNumber": "NCD8250200425",
  "LastPing": "2026-11-19 19:58:19",
  "device_type": "P",
  "status": false
}
```

Sample (2026-11-27): P = `NCD8250200425`, `status: false`, LastPing `2026-11-19 19:58:19`; S = `NCD8250200429`, `status: false`, LastPing `2026-11-24 07:22:58`.

**Not observed:** how the GymOWl server computes `status` / `LastPing` (no server source). Client only trusts the boolean + timestamp from this API. This is **not** SHG’s Fly ADMS `getrequest` heartbeat.

## UI render (observed)

Bundle: `AuthenticatedLayout-*.js` (profile dropdown).

- Device strip renders only when:
  - `route().current() == "admin.dashboard.index"` **and**
  - `device_status.length > 0`
- Per row:
  - `d.status === true` → green-style dot + **`Device Online (P|S)`** (no timestamp in online branch observed)
  - else → red-style `dot-1` + **`Device Offline (P|S)`** + `LastPing` formatted `dd-MM-yyyy H:mm a` (via `LastPing.substring(0,16)` then `date-fns` format)

`(P)` / `(S)` come from API field **`device_type`**, not local ordering.

## Related routes (Ziggy, not used for this strip)

- `admin.biometric.list` → `/biometric/list` (Inertia HTML shell)
- Member/employee Essl push/block/enroll routes

## Implications for SHG compare (path only)

- GymOWl: server `device_status[].status` + `LastPing` from **dashboard counts**.
- SHG today: local `Device.last_seen_at` from **punch ingest** (15m window) — different signal.
- On 2026-11-27 Fly ADMS showed live `getrequest` for `NCD8250200425` while GymOWl still returned `status: false` with LastPing 19-Nov — so GymOWl’s strip can also disagree with Fly heartbeats.

## Explicit non-goals

- No GymOWl writes; no Essl/live device commands; no cookies/tokens copied into other docs.
