# Screen 26 — Convert GP ↔ PP

| Field | Value |
|-------|-------|
| GymOWl path | **MISSING** (no row action / route) |
| SHG path | `/members/<pk>/membership/<id>/convert/` |
| Explored | 2026-11-26 |
| Status | **SHG keep + shell polish** |

**Side inventories:** [`26_membership_convert_GYMOWL_ONLY.md`](26_membership_convert_GYMOWL_ONLY.md) · [`26_membership_convert_SHG_ONLY.md`](26_membership_convert_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision |
|----|---------|--------|-----|----------|
| C01 | Convert in lifecycle menu | No | Yes | **keep** SHG |
| C02 | Confirm → flip GP↔PP + retag payments | N/A | Yes | **keep** |
| C03 | Page shell (title / back / summary) | N/A | Card confirm | **implement** — Convert Plan shell like Transfer |

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| C01 | **closed** | Options → Convert to PP / Convert to GP |
| C02 | **closed** | UI E2E mm33: GP→PP→GP; payment retagged Gym ↔ Personal Programme |
| C03 | **closed** | Convert Plan shell + summary + linked payments |

### Ready for next screen?

- [x] Yes — GymOWl has no Convert; SHG keep. Next screen when agreed.
