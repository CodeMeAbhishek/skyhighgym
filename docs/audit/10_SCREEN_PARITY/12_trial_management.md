# Screen 12 — Trial Management (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/trial/list` |
| SHG path | `/crm/trials/` |
| Explored | 2026-11-24 |
| Status | **Done** — CRM hub; slots → see `38_trial_slot_calendar.md` |

**Side inventories:**

- GymOWl: [`12_trial_management_GYMOWL_ONLY.md`](12_trial_management_GYMOWL_ONLY.md)
- SHG: [`12_trial_management_SHG_ONLY.md`](12_trial_management_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| TR01 | Business Setting nav entry | Yes | Yes | implement hub | **closed** |
| TR02 | List trial activity | Slot bookings | CRM trial-booked leads | hub | **closed** |
| TR03 | Create New slot | Yes | Prospect slots calendar | implement | **closed** (see 38) |
| TR04 | Confirm / status | Slot APIs | Confirm / Unconfirm on lead | implement | **closed** |

## Implementation

- Views: `trial_management`, `trial_confirm` in [`crm/views.py`](../../crm/views.py)
- Template: [`crm/templates/crm/trial_management.html`](../../crm/templates/crm/trial_management.html)
- Tests: `crm/tests/test_trial_management.py` (4 OK)

## Post-implement verification

Re-opened SHG `/crm/trials/` on 2026-11-24 (Business Setting → Trial Management active).

| ID | Status | Notes |
|---|---|---|
| TR01 | closed | Nav under Business Setting |
| TR02 | closed | Lists trial-booked leads; empty + seeded row OK |
| TR03 | closed | Prospect trial slots — `38_trial_slot_calendar.md` |
| TR04 | closed | Confirm → Unconfirm toggle works |

## Out of scope

Facility Slot Management (`/slots/*`), Coupon Management. Prospect trial slots: **`38_trial_slot_calendar.md`**.
