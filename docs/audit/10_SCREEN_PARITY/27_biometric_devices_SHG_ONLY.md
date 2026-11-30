# Biometric / Devices — SHG ONLY

| Field | Value |
|---|---|
| Paths | `/members/devices/` · `/members/punches/unmapped/` |
| Nav | Setting → Biometric; also Attendance → Unmapped PINs; Setting → Unmapped punches |
| Explored | 2026-11-27 |
| Safety | No live enrollment / delete / restart commands from UI |

## `/members/devices/` — Biometric Devices

### Layout / KPIs

- Title **Biometric Devices** (fingerprint icon).
- Subcopy: Active PIN mappings count + note that enrollment stays admin-controlled.
- CTAs: **Unmapped punches** (warning) · **Admin edit** (Django admin changelist).

### Table columns

| Column | Notes |
|---|---|
| Name | Free text (often = serial) |
| Serial | `<code>` |
| Role | Badge `device_type` P/S/T/Q (header role) — **not** GymOWl FACE string |
| Model | Often blank |
| Active | Yes/No badge |
| Last seen | `d-m-Y H:i` or Never |

### Observed data (local)

- **1** device: serial `NCD8250200425`, Role **S**, Active Yes, last seen today.
- Second GymOWl serial `NCD8250200429` **not** in SHG Device table; punch ingest only shows `NCD8250200425`.

### Filters / search / row actions

- Pagination (25/page); no search.
- **No in-app Add/Edit/Delete** — create/update via Django admin only.
- No row menu.

### Empty state

- “No devices registered yet. Add via Django admin or punch ingest auto-registration.”

### Backend

- View: `ops_list_views.device_list` (staff/superuser).
- Model: `Device` (+ `DeviceUserMapping` count).
- `DeviceCommandLog` exists for member block/unblock dry-run — **not** surfaced on this list.

## `/members/punches/unmapped/` — Unmapped PINs (SHG advantage)

### Layout

- Page header + badge **Unmapped: N**.
- Search: PIN / device SN → Apply.
- Table: Time, PIN, Device, Verify, Resolve (if can_mark).

### Resolve actions

- Select member → **Link PIN** (mapping only; phone unchanged).
- Optional **Also set member phone** → posts `set_phone_and_link`.
- Creates/updates `DeviceUserMapping`; links matching `PunchLog` rows.

### Empty / filters

- Search filter; empty handled by template when no punches.

## Not on SHG device list

- In-app Add Biometric modal.
- FACE / Biomax vendor dropdown (SHG uses P/S role + free name/model).
- Live push / restart / delete terminal.
- Online status column (header profile has sync/punch status separately).
