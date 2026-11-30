# Screen 07 — Members Workout Card (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/workout/public-list` · `/workout/private-list` |
| SHG path | `/members/workout-cards/` (AI hub) + per-member plans |
| Explored date | 2026-11-24 |
| Status | **Closed (SHG AI approach)** — GymOWl template library deferred; generate is **workout-only** (diet split to Screen 09) |

**Side inventories:**

- GymOWl: [`07_workout_card_GYMOWL_ONLY.md`](07_workout_card_GYMOWL_ONLY.md)
- SHG: [`07_workout_card_SHG_ONLY.md`](07_workout_card_SHG_ONLY.md)

## Decision

GymOWl’s Public/Private **template library** is not mirrored. SHG uses the same nav label for an **AI workout hub** (search member → generate workout-only → export). Diet is under **DietPlan Management** (Screen 09). Template CRUD removed (`WorkoutCard` deleted in migration `0029`). Legacy `MemberPlan.kind=combined` still listed here.

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| W01 | Nav: Members → Members Workout Card | Yes | Yes (AI hub) | match label | closed |
| W02–W07 | Public/Private templates, Create/Edit/Delete, assign | Yes | Removed | defer templates | deferred |
| W08 | Per-member AI generate + PDF/email | No | Yes | SHG strength | closed |
| W10 | Gym-wide AI hub (search + recent plans) | No | Yes | implement | closed |

## Post-implement verification

| Check | Result |
|---|---|
| Template library removed | Done |
| Hub search → generate | Implemented |
| Recent plans → detail | Implemented |
| ui-ux-pro-max applied to hub (search-first, empty states) | Done within SHG shell |

### Ready for next screen?

- [x] Yes — Membership Analytics (08) when you say go
