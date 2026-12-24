# eSSL X2008 Biometric → Skyhigh (Cloud ADMS, 2026)

## Architecture

```
eSSL X2008 SN 429 (Main Entrance)    ─┐
                                      │  HTTP POST  (device cannot do HTTPS)
eSSL X2008 SN 425 (Second Entrance)  ─┘
                                      ▼
                        adms.skyhighgym.fitness
                        (Cloudflare Worker: adms-proxy)
                             │  Allows only the gym's ISP (ASN 45916), adds X-ADMS-Proxy-Secret,
                             │  proxies HTTP → HTTPS
                             ▼
                        skyhigh-gym.onrender.com  (Render Django)
                             │  /iclock/cdata.aspx       →  adms_punch (ATTLOG, OPERLOG, BIODATA)
                             │  /iclock/getrequest.aspx  →  adms_getrequest (serves queued commands)
                             │  /iclock/devicecmd.aspx   →  adms_devicecmd (command results)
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
| `NCD8250200429` | Main Entrance (ESSL X2008) | P (Primary) | Active |
| `NCD8250200425` | Second Entrance (ESSL X2008) | S (Secondary) | Active |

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
| PIN | Device User ID = `Member.client_id` (= 10-digit mobile, no +91). Not Reg No. |
| DateTime | Local time `YYYY-MM-DD HH:MM:SS` |
| Status | 0=check-in, 1=check-out |
| Verify | 0=password, 1=fingerprint, 4=card, 15=face |

---

## Django endpoints

All three device endpoints require `X-ADMS-Proxy-Secret` (added by the Worker) once
`ADMS_PROXY_SECRET_SHA256` is set on Render; otherwise they answer **403** so the reader keeps
its data and retries.

### `/iclock/cdata.aspx` — `adms_punch`
- `table=ATTLOG`: tab-delimited punches → `ingest_punch(device_sn=SN)` per line; SHA-256 dedupe
- `table=OPERLOG`: `USER PIN=..<TAB>Name=..<TAB>Pri=..<TAB>Card=..` lines → `DevicePinUser` (reader roster)
- `table=BIODATA` (uppercase): sent by the reader itself right after a face enrollment → stored in
  `DeviceBioTemplate` and relayed to the other reader as `DATA UPDATE BIODATA <same fields>`
- Only registered, active serials are processed

### `/iclock/getrequest.aspx` — `adms_getrequest`
- Readers poll every few seconds; serves the oldest PENDING `DeviceCommandQueue` row as
  `C:<cmd_id>:<command>`, otherwise `OK`

### `/iclock/devicecmd.aspx` — `adms_devicecmd`
- Results arrive as `application/octet-stream`, one line per command: `ID=<id>&Return=<code>&CMD=DATA`
- `Return` ≥ 0 → ACK, negative → FAILED (`-1004` = not supported); stored in `DeviceCommandQueue.return_code`

### Staff actions (Devices page)
- **Roster → Refresh from reader**: queues `DATA QUERY USERINFO`; the roster fills in ~1 minute
- **Re-send punches**: queues `DATA QUERY ATTLOG StartTime=<now-30d>\tEndTime=<now>` (reader-local
  time); punches already recorded are skipped

---

## `ingest_punch()` — `members/utils/punch_ingest.py`

- Resolves ATTLOG PIN → Member (order):
  1. Active `DeviceUserMapping.device_user_id`
  2. `Member.client_id` (door User ID SSOT — same as 10-digit mobile)
  3. `Member.phone` (E.164 / digit variants) legacy fallback
- Creates `AttendanceIngestEvent` (full audit trail)
- Creates `PunchLog` (device_sn, pin, punched_at)
- Creates/updates `AttendanceRecord` (marks Present for that date)
- Unmapped PINs: saved to `PunchLog` with `member=None`; resolve via
  `/members/punches/unmapped/` staff screen

---

## URL routing

```python
# gym_manager/urls.py
path('iclock/cdata.aspx',       adms_punch,       name='adms_punch'),
path('iclock/getrequest.aspx',  adms_getrequest,  name='adms_getrequest'),
path('iclock/devicecmd.aspx',   adms_devicecmd,   name='adms_devicecmd'),
```

---

## Cloudflare Worker (adms-proxy)

Deployed at: `adms.skyhighgym.fitness`

The Worker (deployed 2026-12-02):
1. Rejects any request whose network is not in `ALLOWED_ASNS` (plain-text binding, currently `45916`,
   Gujarat Telelink — the only network seen in 7 days of logs) with 403 and logs
   `{"blocked":"asn",...}` to Workers Observability.
2. Adds `X-ADMS-Proxy-Secret` from the `ADMS_PROXY_SECRET` secret binding.
3. Forwards to `https://skyhigh-gym.onrender.com` (same path and query).

Render holds only the secret's SHA-256 in `ADMS_PROXY_SECRET_SHA256`.

**If the gym changes ISP**, the readers get 403 (they keep their punches and retry). Find the new ASN
in Observability (`blocked` events → `asn`), then add it to `ALLOWED_ASNS`
(Workers & Pages → adms-proxy → Settings → Variables), comma-separated.

**Rotating the secret**: generate a new random value, set it as the Worker secret
`ADMS_PROXY_SECRET`, and set Render's `ADMS_PROXY_SECRET_SHA256` to its SHA-256 hex
(`python -c "import hashlib,sys;print(hashlib.sha256(sys.argv[1].encode()).hexdigest())" <secret>`),
then redeploy Render. Readers keep their data during the gap (403 → retry).

---

## Member PIN mapping (SSOT)

**Reader User ID / ATTLOG PIN = `Member.client_id` = 10-digit mobile** (no `+91`).  
Same value is stored on `DeviceUserMapping.device_user_id` when enrolled.  
**Reg No is never the door PIN.** Phone is stored E.164 (`+91…`); door ops always use the 10-digit form.

Members are pushed to both readers from SHG (**Register on reader**) with that User ID.  
Capture the face on either reader; SHG copies it to the other one.

Punch resolves PIN → Member:
1. `DeviceUserMapping.device_user_id` (explicit)
2. `Member.client_id`
3. `Member.phone` (legacy digit / E.164 variants)

Unmapped punches still save to `PunchLog` with `member=None`.
Resolve them in `/members/punches/unmapped/`.

---

## Sale / renew door push (outbox, 2026-12-15)

New-member sale, renew, and upgrade do **not** wait on Cloudinary USERPIC inside the receipt POST.

1. Invoice + membership commit.
2. `schedule_reader_sync_after_sale()` writes `PendingSaleDeviceSync` and runs `sync_member_reader_after_sale(..., include_userpic=False)` on `transaction.on_commit`.
3. Readers get `DATA UPDATE USERINFO` + saved `DATA UPDATE BIODATA` via the normal `DeviceCommandQueue` / `getrequest` drain.
4. Hourly `cron_block_expired` retries any still-`PENDING` outbox rows; `reconcile_device_access` also covers active members missing from a reader after a missed sale push.

Portrait USERPIC for the verify screen is a separate path (Biometric push / member-photo app). Full write-up: [`docs/RECEIPT_SALE_DEVICE_SYNC.md`](RECEIPT_SALE_DEVICE_SYNC.md).

Render web: keep gunicorn **`--workers 2`** so ADMS polls and desk Save do not serialize on one process (dashboard Start Command must match `render.yaml`).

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
| Want to recover missed punches | Network outage on device side | Devices page → **Re-send punches** (last 24 h) |
| Readers stopped syncing, Worker logs show `blocked` | Gym's internet now on a different ISP/ASN | Add the new ASN to `ALLOWED_ASNS` (see Worker section) |
| Readers get 403 from Render, no `blocked` log | Worker secret and `ADMS_PROXY_SECRET_SHA256` don't match | Rotate the secret (see Worker section) |
| Face works on one reader only | Relay command failed on the other reader | Check `DeviceCommandQueue.return_code` for the `DATA UPDATE BIODATA` row |
