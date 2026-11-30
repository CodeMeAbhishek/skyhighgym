# Screen 09 — SHG DietPlan ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Paths | `/members/diet-plans/`; `/members/<pk>/diet/generate/`; shared plan detail |
| Explored | 2026-11-24 (post-split UI) |
| Side | **SHG only** |

## Sidebar

- Top-level **DietPlan Management** (active on hub / diet generate)
- Workout remains under Members → Members Workout Card

## Diet hub

- Search-first hero → Generate diet / View diets
- Recent diet plans: `kind` in diet + combined (legacy)
- Empty state when none

## Generate / detail

- Diet generate saves `MemberPlan.kind=diet` (workout-only Groq schema separate)
- Detail / PDF / WhatsApp show diet section for diet|combined; workout for workout|combined
- Legacy combined banner on detail

## Not mirrored

- GymOWl Public/Private template library, Create Diet Plan CRUD, assign-to-many
