# Screen 16 — GymOWl header profile menu ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | Global chrome on `https://admin.gymowl.in/dashboard` (all authenticated pages) |
| Explored | 2026-11-26 |
| Side | **GymOWl only** — SHG not opened during this inventory |
| Evidence | REA `list_browser_targets` + `inspect_web_page` + `inspect_web_event_listeners` on CDP `127.0.0.1:9222`; DOM/CSS dump (no save/delete/SMS) |

## Trigger (header chrome)

| Control | Notes |
|---|---|
| Workspace / user chip | Gym name (`Skyhigh Gym and Fitness`) + user display name (`AJAY PATHAK`) + avatar + chevron |
| Container class | `userInfoWrapper` (hashed CSS module) |
| Open behavior | **CSS `:hover`** — no direct JS listeners on `userInfoWrapper` (REA listeners empty) |
| Open rule | `.userInfoWrapper:hover .profileDropdownWrapper { visibility: visible; opacity: 1; transform: translateY(0) }` |
| Closed state | `visibility: hidden; opacity: 0; transform: translateY(20px)` |
| Transition | `0.3s ease-in-out` |
| Panel geometry | Absolute, `top: calc(100% + 1px)`, `right: 0`, width ~242px, radius 8px, shadow |

## Dropdown sections (top → bottom)

### 1. Profile identity
- Display name (title)
- Email (subtitle)

### 2. Theme
- Label: **Theme**
- Radios: **Light** (checked observed) / **Dark**
- `input[name=theme]` values `light` | `dark`
- Tied to `data-theme` on document (light/dark CSS variants observed)

### 3. Nav links
| Label | Href (observed) |
|---|---|
| Analytics | `/master/analytics?start_date=…&end_date=…` |
| Configuration | `/configurations` |

### 4. Device status list
- Red status dots (`.dot-1`)
- Rows: **Device Offline (P)** + timestamp; **Device Offline (S)** + timestamp
- Format observed: `DD-MM-YYYY h:mm AM/PM`
- Read-only status strip (no click targets observed on rows)

### 5. Log Out
- Link `/logout`
- Orange/coral text + material `logout` icon
- Separated at bottom of panel

## Behavior notes

- Opens on hover of the whole user chip (including while pointer moves into the dropdown — parent `:hover` keeps it open).
- Theme radios mutate theme (not exercised — read-only inventory).
- Device rows are informational offline alerts for primary/secondary devices.

## Not inventoried this pass

- Notification bell sibling in header (separate control).
- Click-only / keyboard focus open paths beyond CSS `:hover` / `:focus` transition selectors present in stylesheet.
