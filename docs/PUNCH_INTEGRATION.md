# eSSL X2008 → Skyhigh (Fly in the middle, software local)

## Real flow (do not change device Cloud Server)

The X2008 already talks to Fly. Keep that. Local Skyhigh **pulls** punches from Fly into desk SQLite.

```
X2008
  → Fly skyhighgym-punch (169.155.55.103:80)   [unchanged]
  → queue on Fly
  → local Skyhigh polls /gym/punches/pending every few seconds
  → AttendanceIngestEvent (append-only, hash + Fly id dedupe)
  → PunchLog + Present on member
```

Device-facing `/iclock` stays on Fly — the desk app does **not** host ADMS. No LAN retarget. No curl simulation for day-to-day use.

## Device (leave as verified)

| Field | Value |
|-------|--------|
| Server Mode | ADMS |
| Enable Domain Name | Off |
| Server Address | `169.155.55.103` |
| Server Port | `80` |
| HTTPS | Off |

Enroll **User ID = member 10-digit phone** (no `+91`). In the app, phones are stored as E.164 (`+91…`); matching uses `DeviceUserMapping.device_user_id` (usually those 10 digits).

## Local Skyhigh `.env`

```text
PUNCH_WEBHOOK_TOKEN=skyhigh-local-punch-token
PUNCH_FLY_BASE_URL=http://169.155.55.103
PUNCH_FLY_PULL_ENABLED=True
PUNCH_FLY_PULL_INTERVAL_SECONDS=5
```

When the desk app / `runserver` starts, a background puller runs automatically if these are set.

Manual once: `python manage.py pull_fly_punches`

## Fly deploy (required once after code update)

From `C:\Clients\skyhighgym-punch`:

```powershell
fly secrets set GYM_PUNCH_TOKEN=skyhigh-local-punch-token -a skyhighgym-punch
fly deploy -a skyhighgym-punch
```

Optional Fly volume so the queue survives VM restarts:

```powershell
fly volumes create punch_data --size 1 --region sin -a skyhighgym-punch
```

(`fly.toml` mounts `/data` when the volume exists.)

## Ops check

1. Gym app running locally with pull env set.
2. Someone punches on the X2008.
3. Within ~5s: Dashboard “Today’s biometric check-ins”, Attendance Present, member punch history.

## Optional webhook push

If you later expose the gym on the public internet, set on Fly:

`GYM_PUNCH_WEBHOOK_URL=https://…/webhooks/punch/` + same token.  
Pull still works; forward is extra.
