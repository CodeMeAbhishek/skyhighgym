# Screen 09 — DietPlan Management (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/diet/public-list` · `/diet/private-list` |
| SHG path | `/members/diet-plans/` (AI hub) + `/members/<pk>/diet/generate/` |
| Explored date | 2026-11-24 |
| Status | **Done** — SHG AI split (templates deferred) |

**Side inventories:**

- GymOWl: [`09_diet_plan_GYMOWL_ONLY.md`](09_diet_plan_GYMOWL_ONLY.md)
- SHG: [`09_diet_plan_SHG_ONLY.md`](09_diet_plan_SHG_ONLY.md)

## Decision

GymOWl template library deferred. SHG ships **separate** AI Workout vs Diet products (`MemberPlan.kind`).

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| D01 | Top-level DietPlan nav | Yes | Yes | implement | **closed** |
| D02 | Public/Private templates + Create/assign | Yes | No | defer | **deferred** |
| D03 | Member search → plan | Yes | Yes (AI hub) | implement | **closed** |
| D04 | Meal structure view | Yes | Yes (AI meal_plan) | implement | **closed** |
| D05 | PDF export | Yes | Yes (existing) | match | **closed** |
| D06 | Split workout vs diet AI | No (N/A) | Yes | SHG strength | **closed** |

## Implementation

- `MemberPlan.kind` + migration `0030`
- `groq_plans`: workout-only / diet-only schemas
- Hubs: workout-cards (workout+legacy), diet-plans (diet+legacy)
- Generate: `/plans/generate/` workout · `/diet/generate/` diet
- Tests: `members/tests/test_diet_workout_split.py` (8 OK)

## Post-implement verification

Re-opened GymOWl diet lists (prior inventory) and SHG hubs on 2026-11-24.

| ID | Status | Notes |
|---|---|---|
| D01 | closed | Top-level DietPlan Management after Reports |
| D02 | deferred | Template CRUD not built |
| D03 | closed | Search hub → diet generate |
| D04 | closed | Detail shows meal_plan for diet/legacy |
| D05 | closed | Existing PDF/DOCX/email/WA gated by kind |
| D06 | closed | Separate generate + kind filters; legacy combined listed on both hubs |
