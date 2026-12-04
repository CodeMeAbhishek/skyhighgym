# Screen 35 — Member biometric enroll / block

| Field | Value |
|---|---|
| GymOWl path | `/members/profile/biometric?id=` |
| SHG path | `/members/<pk>/biometric/` |
| Explored | 2026-11-27 |
| Status | **Implemented** — software-layer parity; live cmds deferred |

**Side notes:** [`35_biometric_enroll_block_GYMOWL_ONLY.md`](35_biometric_enroll_block_GYMOWL_ONLY.md) · [`35_biometric_enroll_block_SHG_ONLY.md`](35_biometric_enroll_block_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|---|---|---|---|---|---|
| E01 | Profile entry Biometric | Nav tab | Member detail CTA | — | **keep** |
| E02 | Block from Essl | Always visible + confirm | Toggle when allowed | partial | **implement** always-visible + confirm; software flag |
| E03 | Unblock from Essl | Always visible + confirm | Toggle when blocked | partial | **implement** always-visible + confirm |
| E04 | Add Biometric | Live POST add-user-essl | Missing | missing | **implement** software enroll (ensure PIN mapping + dry-run log) |
| E05 | Take FingerPrint | Live POST enroll-user-essl | Missing | hardware | **defer** live fingerprint; show disabled/ deferred note |
| E06 | Visible blocked status | Data only (not UI) | Badge | SHG advantage | **keep** + clarify |
| E07 | Visible enrolled / PIN / device | Not on surface | PIN + mappings | enhance | **implement** enrolled badge + device registry empty state |
| E08 | Confirm dialogs | Modal + Done | None | missing | **implement** confirm on Block / Unblock / Add |
| E09 | Permission gates | Fine profile perms | Member change | OK | **keep** Member change |
| E10 | Command history | Toast only | Command log table | SHG advantage | **keep** (include ENROLL) |
| E11 | Live Essl push | Always (their API) | `DEVICE_COMMANDS_LIVE` | safety | **defer** live; default off |

## Recommended build order

1. Extend `DeviceCommandLog` + `queue_device_command` for ENROLL (mapping ensure, no live send).
2. Biometric template: status badges, Block/Unblock/Add, confirms, no-device empty, deferred FingerPrint note.
3. Re-verify GymOWl (read-only) + SHG dry-run actions.

## Files likely touched

- `members/models.py` (`DeviceCommandLog` actions)
- `members/utils/device_access.py`
- `members/views.py` (`member_biometric`)
- `members/templates/members/member_biometric.html`
- `docs/ux/SHG_SURFACES.md`
- this note + SHG/GymOWl side notes

## Post-implement verification

| ID | Feature | Result | Notes |
|---|---|---|---|
| E02–E04 | Block / Unblock / Add | **closed** | UI + dry-run `DeviceCommandLog`; confirms on submit |
| E05 | Take FingerPrint | **deferred** | Disabled control + copy; live enroll not shipped |
| E06–E07 | Status badges / PIN / devices | **closed** | Enrolled, blocked, PIN, device count + empty registry CTA |
| E08 | Confirm dialogs | **closed** | `confirm()` on Block / Unblock / Add |
| E09 | Permissions | **closed** | Member view/change |
| E10 | Command log | **closed** | Shows ENROLL / BLOCK / UNBLOCK dry runs |
| E11 | Live push | **deferred** | `DEVICE_COMMANDS_LIVE` default off; no terminal POSTs |

Re-verify (2026-11-27): GymOWl `/members/profile/biometric?id=650994` still shows Block / Unblock / Add / Take FingerPrint (read-only). SHG `/members/29/biometric/` shows Enrolled + Allowed + Dry run + four actions; smoke `queue_device_command` ENROLL/BLOCK/UNBLOCK → `DRY_RUN` only.

## 2026-12-04 update (live push on)

| ID | Change | Result |
|----|--------|--------|
| E06 | Labels | **Blocked** / **Unblocked** (not Suspended/Active) on full page + profile Biometric tab |
| E06b | Memberships pane | Red **Door access blocked** / green **Door access unblocked** from `is_device_blocked` |
| E11 | Live push | **On in prod** (`DEVICE_COMMANDS_LIVE=True`) |
| E12 | Auto on sale | **closed** — `sync_member_reader_after_sale` after new member / renew / upgrade; no wait for Push to reader |

See also: `50_session_2026-12-04.md`, `CLAUDE.md` (Live push / Auto push on sale).
