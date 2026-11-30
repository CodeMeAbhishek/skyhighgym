# Screen 16 — SHG header profile menu ONLY

| Field | Value |
|---|---|
| App | SHG |
| Path | Global chrome on authenticated pages (e.g. `/dashboard/`) |
| Explored | 2026-11-26 |
| Side | **SHG only** — GymOWl not re-opened during this inventory |

## Trigger (header chrome)

| Control | Notes |
|---|---|
| User button | Outline light Bootstrap `dropdown-toggle`; icon + truncated `user.username` |
| Open behavior | **Click** (`data-bs-toggle="dropdown"`) — not hover |
| Panel | Bootstrap `dropdown-menu dropdown-menu-end` |

## Dropdown sections (current)

1. Username row (`dropdown-item-text`) — no email
2. Divider
3. **My Profile** → `user_profile`
4. **Logout** POST form → `logout`

## Missing vs GymOWl inventory (observed absence only)

- No gym name on trigger chip
- No hover-open panel
- No Theme Light/Dark
- No Analytics / Configuration links in this menu
- No device online/offline status strip
- Logout is Bootstrap default (not coral accent block)

## Related SHG destinations (exist elsewhere, not in this menu)

| Label candidate | SHG URL name |
|---|---|
| Membership Analytics | `members:membership_analytics` |
| CRM / Configuration-ish | `crm:settings` |
| Biometric devices | `members:device_list` |
| My Profile | `user_profile` |
| Logout | `logout` |

## Device data available in SHG

- Model `members.Device`: `name`, `serial_number`, `is_active`, `last_seen_at`
- No (P)/(S) labels stored; can map by ordered active devices
