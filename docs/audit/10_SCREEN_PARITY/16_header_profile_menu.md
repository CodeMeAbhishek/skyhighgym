# Screen 16 — Header profile menu (hover)

| Field | Value |
|---|---|
| GymOWl path | Global header user chip on authenticated pages |
| SHG path | Global `app-topbar` user menu |
| Explored date | 2026-11-26 |
| Status | **Implemented** — hover menu live; H04 Dark enabled 2026-11-27 |

**Side inventories**

- GymOWl: [`16_header_profile_menu_GYMOWL_ONLY.md`](16_header_profile_menu_GYMOWL_ONLY.md)
- SHG: [`16_header_profile_menu_SHG_ONLY.md`](16_header_profile_menu_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|---|---|---|---|---|---|
| H01 | Open on hover (CSS `:hover` + focus-within) | Yes | Click-only Bootstrap | gap | implement |
| H02 | Trigger: gym name + user name + avatar/chevron | Yes | Username only | gap | implement |
| H03 | Panel: display name + email | Yes | Username only | gap | implement |
| H04 | Theme Light / Dark radios | Yes | Dark was disabled | gap | **implement** — SHG slate dark tokens + Bootstrap `data-bs-theme` |
| H05 | Analytics link | `/master/analytics` | Missing in menu | gap | map → `members:membership_analytics` |
| H06 | Configuration link | `/configurations` | Missing in menu | gap | map → `crm:settings` |
| H07 | Device Offline (P)/(S) + timestamps | Yes | Missing | gap | implement from `Device.last_seen_at` |
| H08 | Log Out accent + icon | Coral block | Default item | gap | implement (keep POST logout) |
| H09 | My Profile | Not in this menu | Present | SHG keep | keep |

## Files likely touched

- `templates/base.html` — hover menu markup + CSS
- `gym_manager/context_processors.py` — device status for header
- `gym_manager/settings.py` — register processor if needed
- Parity docs above

## Post-implement verification (2026-11-26)

| ID | Result | Notes |
|---|---|---|
| H01 | **closed** | CSS `:hover` + `:focus-within`; focus-within verified (opacity 1, visible) |
| H02 | **closed** | Trigger shows gym name + user + logo avatar + chevron |
| H03 | **closed** | Panel title + email |
| H04 | **closed** | Light/Dark radios; `shg_theme.css` + localStorage; contrast-safe surfaces |
| H05 | **closed** | Analytics → membership analytics |
| H06 | **closed** | Configuration → CRM settings |
| H07 | **closed** → **refined 2026-11-27** | Was punch-only Offline (false alarms). Now: Online / No recent punch / Sync unreachable from Fly pull cache + `last_seen_at`. See [`16_device_status_GYMOWL_ONLY.md`](16_device_status_GYMOWL_ONLY.md) / [`16_device_status_SHG_ONLY.md`](16_device_status_SHG_ONLY.md) |
| H08 | **closed** | Coral Log Out POST |
| H09 | **closed** | My Profile retained |

### Ready for next screen?

- [x] Yes
