# Screen 27 — Biometric / Devices (+ Unmapped PINs)

| Field | Value |
|---|---|
| GymOWl path | `/biometric/list` |
| SHG paths | `/members/devices/` · `/members/punches/unmapped/` |
| Explored date | 2026-11-27 |
| Status | **Implemented** — agreed gaps; live cmds skipped |

**Side notes:** [`27_biometric_devices_GYMOWL_ONLY.md`](27_biometric_devices_GYMOWL_ONLY.md) · [`27_biometric_devices_SHG_ONLY.md`](27_biometric_devices_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|---|---|---|---|---|---|
| B01 | Device registry list | Yes | Yes | Columns differ (FACE vs Role P/S) | **keep** SHG Role + Last seen / Active (advantage) |
| B02 | Add device in staff UI | Modal (serial/type/model/vendor) | Admin only | Staff friction | **implement** staff Add form (no live cmds) |
| B03 | Edit device in staff UI | Bundle supports Edit; **row menu empty stub** | Admin only | Both weak | **implement** staff Edit (working, unlike GymOWl stub) |
| B04 | Delete device | DeleteModal wired; **unreachable from row** | Admin only | — | **defer** delete (safety; use admin / deactivate) |
| B05 | Soft Active flag | No on list | Yes | — | **keep** |
| B06 | Last seen / activity | No on list | Yes | — | **keep** |
| B07 | Fly sync hint on list | No | Header only | Ops value | **implement** compact sync caption on list |
| B08 | Unmapped PIN queue | Not on Biometric screen | Full hub + resolve | SHG advantage | **keep** |
| B09 | Link Unmapped from devices | No | Yes CTA | — | **keep** (+ count badge) |
| B10 | Bulk push / restart / enroll | Catalog elsewhere; not this list | Not on list | Hardware risk | **skip** live commands |
| B11 | Second terminal SN in SHG | 2 devices | 1 device | Data gap | **ops** — Add form enables register `NCD8250200429` |
| B12 | Vendor Biomax/ESSL dropdown | Yes (`is_biomax`) | Name/model free text | — | **defer** vendor enum; name can say ESSL |

## Recommended build order

1. Staff Add / Edit device (serial, name, model, role, active) on `/members/devices/`.
2. Sync caption + unmapped count badge on devices page.
3. Re-verify UI; no live hardware POSTs.

## Files likely touched

- `members/ops_list_views.py`, `members/forms.py` (or local form), `members/templates/members/device_list.html`, `members/urls.py`
- This note + SHG surfaces if needed

## Post-implement verification

| ID | Feature | Result | Notes |
|---|---|---|---|
| B01 | Registry list | **closed** | Role / Active / Last seen kept |
| B02 | Staff Add | **closed** | `/members/devices/add/` — E2E added `NCD8250200429` |
| B03 | Staff Edit | **closed** | Row Edit → form (GymOWl row menu still stub) |
| B07 | Sync caption | **closed** | “Fly sync OK · last pull …” on list |
| B09 | Unmapped badge | **closed** | CTA shows count (83) |
| B04/B10 | Delete / live cmds | **deferred / skip** | Safety |
| B12 | Biomax enum | **deferred** | Name/model free text |

### Remaining / deferred

- Device delete in staff UI
- Vendor Biomax/ESSL enum
- Live push / restart / enroll

### Ready for next screen?

- [x] Yes

