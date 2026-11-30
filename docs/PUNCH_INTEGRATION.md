# eSSL X2008 Biometric → Skyhigh (Cloud ADMS, 2026)

## Architecture

```
eSSL X2008 (Vadodara)
  │  HTTP POST  (device cannot do HTTPS)
  ▼
adms.skyhighgym.fitness  (Cloudflare Worker: adms-proxy)
  │  Proxies HTTP → HTTPS
  ▼
app.skyhighgym.fitness  (Render Django)
  │  /iclock/cdata.aspx  →  members/adms_views.py
  │  /iclock/getrequest.aspx  →  200 OK stub
  ▼
ingest_punch()  →  AttendanceIngestEvent + PunchLog + AttendanceRecord
  ▼
Supabase Postgres
```

**Why Cloudflare Worker?** The device sends plain HTTP. Cloudflare cannot proxy a CNAME that points to another Cloudflare host (Error 1000). The Worker receives HTTP at the edge and forwards as HTTPS to Render — no local process needed.

---

## Device settings (eSSL X2008)

| Field | Value |
|-------|-------|
| Server Mode | ADMS |
| Enable Domain Name | On |
| Server Address | `adms.skyhighgym.fitness` |
| Server Port | `80` |
| HTTPS | Off |

Device SN: `NCD8250200425`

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

## Django endpoint

`members/adms_views.py` — `adms_punch` view:
- No token auth (device can't send headers)
- Parses ATTLOG lines, calls `ingest_punch()` per line
- Idempotent: SHA-256 hash deduplication
- Dedup window: 60 seconds (anti-buddy-punch)
- Returns `200 OK` for all valid requests (device retries on non-200)
- Only logs on errors to conserve RAM

`members/utils/punch_ingest.py` — `ingest_punch()`:
- Resolves PIN → Member via `DeviceUserMapping` or phone match
- Creates `AttendanceIngestEvent` (audit log)
- Creates `PunchLog`
- Creates/updates `AttendanceRecord` (marks Present)

---

## URL routing

```python
# gym_manager/urls.py
path('iclock/cdata.aspx', adms_punch, name='adms_punch'),
path('iclock/getrequest.aspx', lambda r: HttpResponse('OK'), name='adms_getrequest'),
```

---

## Cloudflare Worker (adms-proxy)

Deployed at: `adms.skyhighgym.fitness`

```js
export default {
  async fetch(request) {
    const url = new URL(request.url);
    url.hostname = 'skyhigh-gym.onrender.com';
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

Enroll members on the device with **User ID = 10-digit mobile number** (no `+91`).

The app resolves PIN → Member via:
1. `DeviceUserMapping.device_user_id` (explicit mapping in Django admin)
2. Fallback: `Member.phone` match (strips `+91`, tries variants)

Unmapped punches still save to `PunchLog` with `member=None` — link them later in Django admin → PunchLog.

---

## Monitoring

- **Cloudflare** → Workers & Pages → adms-proxy → Observability: live request log
- **Render** → skyhigh-gym → Logs: Django errors only (verbose logs suppressed)
- **Django admin** → AttendanceIngestEvent: full audit trail
- **Django admin** → PunchLog: all punches, mapped and unmapped

Device heartbeat: `GET /iclock/getrequest.aspx` every 30 seconds — confirms connectivity.

---

## Fly.io (decommissioned)

Fly.io (`skyhighgym-punch`) is no longer used. The app still tries to pull from it on startup and logs `Fly punch pull failed status=401` — this is harmless noise. The management command should be removed from the startup sequence.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Device shows "not connected" | Worker down or DNS not propagated | Check adms-proxy in Cloudflare |
| `getrequest` 200 but no punches | ATTLOG parse error | Check Render logs for ADMS warnings |
| Punches save but `member_id=None` | PIN not mapped | Add DeviceUserMapping in admin or fix phone |
| `503` on cdata.aspx | Old deploy without PUNCH_WEBHOOK_TOKEN | Redeploy after setting env var |
