# Biometric / Devices — GymOWl ONLY

| Field | Value |
|---|---|
| Path | `/biometric/list` (Setting → Biometric) |
| Explored | 2026-11-27 |
| Method | Live UI + `BiometricList` / `BiometricAddUpdate` / `DeleteModal` SPA chunks |
| Safety | No Submit / Delete; no live device commands |

## Layout / chrome

- Sidebar **Setting → Biometric** (fingerprint icon); sibling **Gym Details**.
- Page title **Biometric**; primary CTA **+ Add Biometric** (permission `Biometric.add`).
- Card **Biometric List** with table + pagination.

## Table columns (observed)

| Column | Sample / notes |
|---|---|
| Id | `347`, `346` |
| Serial No. | `NCD8250200425`, `NCD8250200429` |
| Device Type. | `FACE` |
| Model No. | `AI MARS` |
| Device Name | Displayed as **ESSL** / **Biomax** / **No device** from `is_biomax` (`0` / `1` / other) — not free-text name |
| Action | `more_vert` Bootstrap dropdown |

Rows observed: 2 FACE / AI MARS terminals (same serials as header device-status work).

## Filters / search

- None on this screen.
- Pagination: « Previous / page / Next »; **Rows per page** default **5** (`per_page_row` query).

## Add Biometric modal (opened; not submitted)

Fields:

| Label | Control | Name / notes |
|---|---|---|
| Serial No.* | text | `device_serial_no` (max ~30 keypress guard) |
| Device Type | text | `device_type` |
| Device Model | text | `device_model_no` |
| Select Device Name | dropdown | options **Biomax** (`1`), **ESSL** (`0`) via `device_name` callback |
| Submit | button | POST `admin.biometric.create-update` |

Title switches to **Edit Biometric** when `biometric.id` is set (edit shell exists in `BiometricAddUpdate`).

## Row actions (critical)

- UI shows Action `more_vert`, but `BiometricList` chunk mounts an **empty** Bootstrap `Dropdown` (title `more_vert` only — **no menu children**).
- `DeleteModal` + edit state are imported/mounted, yet **row handlers do not call them** in the current bundle.
- Practical result on 2026-11-27: **Add works; Edit/Delete row menus are non-functional stubs** in this build.
- Ziggy names present: `admin.biometric.list`, `admin.biometric.create-update` (create path string), `admin.biometric.delete`.

## Not on this screen

- Online / last-ping / status column (status lives on dashboard `device_status`, not this list).
- Unmapped PIN queue.
- Bulk push members/staff to device.
- Per-member block/unblock / take fingerprint (member-profile flows elsewhere).
- Restart device command (not in these chunks).

## Empty / errors

- Empty list: table section only renders when `biometric_list.data.length > 0` (no dedicated empty card observed in chunk).
- Toast on delete success: “Biometric deleted successfully.” (unreachable via current row UI).

## Related APIs / props (from chunks)

- Inertia prop `biometric_list` (`data`, `links`, `per_page`).
- List fields used: `id`, `device_serial_no`, `device_type`, `device_model_no`, `is_biomax`.
