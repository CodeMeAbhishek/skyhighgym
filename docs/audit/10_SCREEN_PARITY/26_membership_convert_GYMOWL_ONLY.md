# Screen 26 — Convert GP ↔ PP — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Path | **No dedicated convert route found** |
| Explored | 2026-11-26 |
| Side | **GymOWl only** |
| Evidence | Live UI member `842372` Active Membership `more_vert` + Edit Membership modal; SPA bundle search (`app-TkcCBxSR.js`) — no `/…convert…` routes (only unrelated `convertValue`) |

## Active Membership row menu (observed)

Edit Membership · Delete Membership · Transfer · Freeze · Upgrade · Renew · Resale · Add-On Days · Print ID Card

**No** Convert / Convert to PP / Convert to GP / Change program type.

## Edit Membership modal (observed — Submit not clicked)

| Field | Notes |
|-------|-------|
| Membership Name | Display |
| Duration | Display |
| Sessions | e.g. 25/25 |
| Start Date | Editable control present |
| End Date | Display / control |
| Trainer | Select Trainer |
| Submit | Present — not clicked |

No program-type / GP↔PP control on this modal.

## Conclusion

GymOWl **does not expose** a Convert GP↔PP lifecycle action on the membership row or edit modal in this build. SHG Convert is an SHG-owned capability (not a GymOWl mirror gap).

## Explicit non-goals

- No Submit on Edit Membership
- Do not invent a GymOWl convert URL
