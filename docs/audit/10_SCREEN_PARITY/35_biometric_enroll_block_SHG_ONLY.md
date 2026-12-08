# Member biometric enroll / block — SHG ONLY

| Field | Value |
|---|---|
| Path | `/members/<pk>/biometric/` |
| Explored | 2026-11-27 |
| Method | Live UI (member 29) + `member_biometric` view/template + `device_access` |
| Safety | No live terminal commands; `DEVICE_COMMANDS_LIVE` default off |

## Entry

- Member detail → **Biometric** button (`members:member_biometric`)
- Setting → Biometric Devices list is separate (`/members/devices/`, screen 27)

## Layout

- Page title **Biometric**; subtitle name + reg no + “Essl device access”
- Back to member
- Cards: **Device status**, **Device mappings**, **Command log**

## Device status (observed)

| Field | Sample / notes |
|---|---|
| Device PIN | `9876500123` (from `member.client_id` / `member.terminal_pin`) |
| Software block | Badge **Allowed** / **Blocked from Essl** via `member.is_device_blocked` |
| Live device send | **Dry run only** badge when live flag off |

## Actions

| Control | Present | Behavior |
|---|---|---|
| **Block from Essl** | Yes (when not blocked) | POST `action=BLOCK` → `queue_device_command` sets `is_device_blocked`, dry-run log |
| **Unblock from Essl** | Yes (when blocked) | POST `action=UNBLOCK` |
| **Add Biometric** / Enroll | **Missing** | — |
| **Take FingerPrint** | **Missing** | — |
| Confirm dialog | **Missing** | Immediate submit |
| Permission | `Member.view` / `Member.change` | Coarser than GymOWl profile perms |

## Mappings / log

- Table: PIN / User ID, Device, Source, Active (empty copy if none)
- Command log: When / Action / Status / By (empty: “No block/unblock commands yet.”)
- `DeviceCommandLog` actions today: **BLOCK**, **UNBLOCK** only

## Empty / no-device

- Mapping empty state exists
- No dedicated empty state when **Device** registry has zero terminals
- No enrolled badge separate from mapping table

## Live hardware

- `device_commands_live()` gates QUEUED vs DRY_RUN; default off
- Take FingerPrint deferred (disabled in UI)

## Post-implement (same day)

- **Add Biometric** → software `ENROLL` (ensure PIN mapping + dry-run log)
- Block / Unblock always visible (inactive state disabled) + confirm copy
- Status: Enrollment badge, software block, device count, dry-run badge
- Empty registry CTA when `device_count == 0`
