# Screen 07 — GymOWl Members Workout Card ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/workout/public-list` (+ `/workout/private-list`) |
| Explored | 2026-11-24 (live UI a11y + screenshots; CDP REA target was on another GymOWl tab) |
| Side | **GymOWl only** — SHG not opened during this inventory |
| Evidence | Browser snapshots under agent browser-logs; nav under Members → Members Workout Card |

## Page chrome

- Title: **Members Workout Card**
- Primary CTA: **+ Create Workout** (not submitted)
- Tabs: **Public** | **Private**
- Nav: Members ▾ → Members Workout Card (active)

## Public list

- Heading: **All Workout Plan ( N )** (observed N=17)
- Rows per page: 5 (control present)
- Pagination: Previous / numbered / Next

### Plan card (each row)

- Plan name (examples observed): weight gain level 2/1, weight loss level 3, weight loss female level 1, weight Loss Male
- **Search Members** control (assign plan to member — not submitted)
- Expand / collapse chevron
- **more_vert** menu → **Edit**, **Delete** (Delete **not** clicked)

### Expanded plan body

- Days as section bars (e.g. Monday, Tuesday)
- Per day: muscle-group accordions (e.g. BACK, LEG, TRAPEZIUS, CARDIO, BICEP)
- Nested exercise columns when fully expanded: **Exercise Name**, **Sets**, **Reps**, **Weight/Time**

## Private list

- Same chrome / Create Workout CTA
- This workspace: **empty** content (no private plans observed)

## Flows observed (read-only)

1. Land Public list → count + paginated plan cards
2. Expand one plan → day + muscle-group structure
3. Open row menu → Edit / Delete labels only; Escape
4. Open Private list → empty

## Not invoked

- Create Workout submit, Edit save, Delete, member assign from Search Members
