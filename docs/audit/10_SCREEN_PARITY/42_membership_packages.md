# Screen 42 — Membership Packages (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/membership-plan/list` |
| SHG path | `/members/packages/` |
| Explored date | 2026-11-29 |
| Status | **Done** — catalogue + list UI parity |

**Side inventories:**

- GymOWl: [`42_membership_packages_GYMOWL_ONLY.md`](42_membership_packages_GYMOWL_ONLY.md)
- SHG: [`42_membership_packages_SHG_ONLY.md`](42_membership_packages_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| P01 | Category count cards + filter | Yes (7/3/0/0/0) | Yes | implement | **closed** |
| P02 | Search packages | Yes | Yes | implement | **closed** |
| P03 | Sessions column | Yes | Yes | implement | **closed** |
| P04 | Price matches screen rake | Yes | Yes (`base_rate`/`rack_rate`) | implement | **closed** |
| P05 | Active/Inactive match GymOWl | Yes | Yes | implement | **closed** |
| P06 | Exactly GT7 + PT3 catalogue active set | Yes | Yes (+ 2 inactive leftovers) | implement | **closed** |
| P07 | Add / Edit package | Yes | Yes | keep | **closed** |
| P08 | GymOWl ID column | Yes | No (internal pk only) | defer | deferred — not client-facing |

## Implementation

- Sync command deactivates non-catalogue extras (`GYM WORKOUT(4 days)`, `Imported Plan`)
- List UI: category cards, search, Sessions column inside existing Bootstrap shell
- Tests: `PackageUITests.test_package_list_and_toggle` covers Sessions + category/search filters

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| P01 | closed | Cards show **7 / 3 / 0 / 0 / 0** — matches GymOWl |
| P02–P05 | closed | Search + Sessions + prices/sessions/active match GT+PT screens |
| P06 | closed | Re-synced 2026-12-02: deactivated 6 seed leftovers still active in prod; active = GT4 + PT3 (inactive GT3 match GymOWl Off) |
| P08 | deferred | ID column not required for staff workflow |

### Edit Package + biometric (follow-on)

See [`42b_edit_package_biometric_GYMOWL_ONLY.md`](42b_edit_package_biometric_GYMOWL_ONLY.md) — full GymOWl Edit Package field map and biometric linkage (package form does **not** wire devices; Session Days are schedule only).

### Ready for next screen?

- [x] Yes (catalogue list). Edit-form field parity vs SHG package form is a separate gap.
