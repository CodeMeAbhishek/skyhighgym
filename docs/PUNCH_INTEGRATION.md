# eSSL X2008 Biometric → Skyhigh (Cloud ADMS, 2026)

## Architecture

```
eSSL X2008 SN 425 (Main Entrance)   ─┐
                                      │  HTTP POST  (device cannot do HTTPS)
eSSL X2008 SN 429 (Second Entrance)  ─┘
                                      ▼
                        adms.skyhighgym.fitness
                        (Cloudflare Worker: adms-proxy)
                             │  Proxies HTTP → HTTPS
                             ▼
                        app.skyhighgym.fitness  (Render Django)
                             │  /iclock/cdata.aspx  →  members/adms_views.py
                             │  /iclock/getrequest.aspx  →  adms_getrequest
                             │  /iclock/trigger-upload/  →  adms_trigger_upload
                             ▼
                        ingest_punch(device_sn)
                             │
                             ▼
                        AttendanceIngestEvent + PunchLog + AttendanceRecord
                             ▼
                        Supabase Postgres
```

**Why Cloudflare Worker?** The device sends plain HTTP. Cloudflare cannot proxy a
CNAME that points to another Cloudflare host (Error 1000). The Worker receives HTTP
at the edge and forwards as HTTPS to Render — no local process needed.

Both terminals share the **same** Worker and Django endpoint. Each punch carries its
own `SN` query param so records are attributed to the correct device.

---

## Registered devices

| Serial | Name | Role | Status |
|--------|------|------|--------|
| `NCD8250200425` | Main Entrance (ESSL X2008) | P (Primary) | Active |
| `NCD8250200429` | Second Entrance (ESSL X2008) | S (Secondary) | Active |

Both rows are in the Django `Device` table. Run `python manage.py setup_devices` to
re-create them if the DB is wiped.

---

## Device settings (eSSL X2008)

Configure **each** terminal with the same settings:

| Field | Value |
|-------|-------|
| Server Mode | ADMS |
| Enable Domain Name | On |
| Server Address | `adms.skyhighgym.fitness` |
| Server Port | `80` |
| HTTPS | Off |

The device uses its own serial number as the `SN` query param automatically.

---

## ATTLOG format

The device POSTs to `/iclock/cdata.aspx?SN=<SN>&table=ATTLOG&Stamp=9999`:

```
PIN\tDateTime\tStatus\tVerify\tWorkCode\tReserved
```

Example line:
```
1234	2026-11-30 16:05:12	0	1	0	0
```

| Field | Meaning |
|-------|---------|
| PIN | Device user ID (usually 10-digit phone without +91) |
| DateTime | Local time `YYYY-MM-DD HH:MM:SS` |
| Status | 0=check-in, 1=check-out |
| Verify | 0=password, 1=fingerprint, 4=card, 15=face |

---

## Django endpoints

### `/iclock/cdata.aspx` — `adms_punch`
- Accepts ATTLOG `POST` from either device
- No token auth (device can't send custom headers; Worker proxies headers as-is)
- Parses tab-delimited lines, calls `ingest_punch(device_sn=SN)` per line
- Idempotent: SHA-256 hash deduplication; dedup window 60 s (anti-buddy-punch)
- Returns `200 OK` always — device retries on non-200

### `/iclock/getrequest.aspx` — `adms_getrequest`
- Device polls every 30 s to check for server commands
- Normally returns `OK`
- When a full ATTLOG dump is requested (via trigger-upload), returns `C:DATA:ATTLOG`
  once; device then POSTs its entire stored log to `cdata.aspx`

### `/iclock/trigger-upload/` — `adms_trigger_upload`
- `POST` from staff browser/script to request a full historical ATTLOG dump
- Sets an in-memory flag; next `getrequest` poll picks it up
- Useful for recovering missed punches after a network outage

---

## `ingest_punch()` — `members/utils/punch_ingest.py`

- Resolves PIN → Member via `DeviceUserMapping` or `Member.phone` fallback
- Creates `AttendanceIngestEvent` (full audit trail)
- Creates `PunchLog` (device_sn, pin, punched_at)
- Creates/updates `AttendanceRecord` (marks Present for that date)
- Unmapped PINs: saved to `PunchLog` with `member=None`; resolve via
  `/members/punches/unmapped/` staff screen

---

## URL routing

```python
# gym_manager/urls.py
path('iclock/cdata.aspx',       adms_punch,          name='adms_punch'),
path('iclock/getrequest.aspx',  adms_getrequest,     name='adms_getrequest'),
path('iclock/trigger-upload/',  adms_trigger_upload, name='adms_trigger_upload'),
```

---

## Cloudflare Worker (adms-proxy)

Deployed at: `adms.skyhighgym.fitness`

The Worker forwards all requests to the Render custom domain. Update the upstream URL
if the Render service name changes:

```js
export default {
  async fetch(request) {
    const url = new URL(request.url);
    url.hostname = 'app.skyhighgym.fitness';   // Render custom domain
    url.protocol = 'https:';
    url.port = '';
    const upstream = new Request(url.toString(), {
      method: request.method,
      headers: request.headers,
      body: ['GET', 'HEAD'].includes(request.method) ? undefined : request.body,
    });
    return fetch(upstream);
  },
};
```

To update: Cloudflare dashboard → Workers & Pages → adms-proxy → Edit code.

---

## Member PIN mapping

Enroll members on each device with **User ID = 10-digit mobile number** (no `+91`).

Punch resolves PIN → Member:
1. `DeviceUserMapping.device_user_id` (explicit, preferred)
2. Fallback: `Member.phone` (strips `+91`, tries variants)

Unmapped punches still save to `PunchLog` with `member=None`.
Resolve them in `/members/punches/unmapped/`.

---

## Monitoring

- **Cloudflare** → Workers & Pages → adms-proxy → Observability: live request log
- **Render** → skyhigh-gym → Logs: errors only (verbose logging suppressed)
- **Django** → AttendanceIngestEvent: full audit trail per punch
- **Django** → PunchLog: all punches, mapped and unmapped
- **Header device strip**: both devices show P / S badge + last punch time

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Device shows "not connected" | Worker down or DNS not propagated | Check adms-proxy in Cloudflare |
| `getrequest` 200 but no punches | ATTLOG not reaching `cdata.aspx` | Check Worker logs; verify Server Address on device |
| Only SN 425 punching, 429 silent | SN 429 not configured for cloud ADMS | Set Server Address to `adms.skyhighgym.fitness` on device |
| Punches save but `member_id=None` | PIN not mapped | Add `DeviceUserMapping` or fix member phone |
| Want to recover missed punches | Network outage on device side | `POST /iclock/trigger-upload/` from staff screen or curl |
