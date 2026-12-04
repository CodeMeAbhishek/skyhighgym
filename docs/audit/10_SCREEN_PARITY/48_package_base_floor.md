# Screen 48 — Package Rack / Base rates + sale floor

| Field | Value |
|---|---|
| Explored | 2026-12-04 |
| Method | GymOWl Inertia `plan_list` (read-only) + SHG DB |
| Safety | No GymOWl save/delete |

## GymOWl ONLY — all packages (rack / base)

List Price column = `rake_price`. Edit modal: Rack Rate = list; Base Rate = minimum authorized floor.

### General Training (`plan_type=1`)

| ID | Name | Dur | Sessions | Rack | Base | Active |
|---|---|---|---|---|---|---|
| 18442 | GYM WORKOUT | 13M | 325 | 13000 | **1** | Off |
| 17698 | GYM WORKOUT | 8M | 200 | 13000 | **9500** | Off |
| 17611 | Gym Workout | 2M | 50 | 6000 | 6000 | Off |
| 15622 | GYM WORKOUT | 12M | 300 | 18000 | **1** | On |
| 15621 | GYM WORKOUT | 6M | 150 | 11000 | **1** | On |
| 15620 | GYM WORKOUT | 3M | 75 | 7000 | **1** | On |
| 15619 | GYM WORKOUT | 1M | 25 | 3000 | **1** | On |

### Personal Training (`plan_type=2`)

| ID | Name | Dur | Sessions | Rack | Base | Active |
|---|---|---|---|---|---|---|
| 17869 | Personal Training | 2M | 24 | 18000 | **16000** | On |
| 15718 | Personal Training | 3M | 36 | 25000 | 25000 | On |
| 15717 | Personal Training | 1M | 12 | 9000 | **6000** | On |

## SHG ONLY — before change

| SHG id | Match | Rack | Base | Active |
|---|---|---|---|---|
| 13 | GT 1M/25 | 3000 | 3000 | On |
| 10 | GT 2M/50 | 6000 | 6000 | Off |
| 9 | GT 3M/75 | 7000 | 7000 | On |
| 14 | GT 6M/150 | 11000 | 11000 | On |
| 16 | GT 8M/200 | 13000 | 13000 | Off |
| 15 | GT 12M/300 | 18000 | 18000 | On |
| 17 | GT 13M/325 | 13000 | 13000 | Off |
| 18 | PT 1M/12 | 9000 | 9000 | On |
| 19 | PT 2M/24 | 18000 | 18000 | On |
| 20 | PT 3M/36 | 25000 | 25000 | On |

- Sale prefill / list Price used `base_rate`
- No hard floor on discounted net

## Gaps → implement

| # | Gap | Action |
|---|---|---|
| G1 | Base rates ≠ GymOWl | Data migration: set Base to GymOWl values (GT active → ₹1, PT floors as above) |
| G2 | Prefill / list Price should be Rack | Use `rack_rate` for suggested sell + package list Price |
| G3 | No floor | Reject sale/renew/upgrade when net (list − discount) &lt; `base_rate` |
| G4 | Labels | Base = minimum sell price (floor); Rack = list / MRP |

## Post-implement verification

- [x] GymOWl PT re-check 2026-12-04: 17869 18k/16k, 15718 25k/25k, 15717 9k/6k (unchanged)
- [x] SHG DB after `0073_sync_package_base_rates_gymowl`: all 10 rows match GymOWl rack/base
- [x] Prefill / list Price → `rack_rate`; Base = floor (`members/utils/package_pricing.py`)
- [x] Tests: `members.tests.test_package_base_floor` (6) OK — discount below base rejected; at-floor allowed
- [x] Sale/renew/upgrade forms + wizard JS clamp to floor; package form labels updated
