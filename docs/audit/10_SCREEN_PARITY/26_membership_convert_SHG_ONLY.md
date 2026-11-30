# Screen 26 — Convert GP ↔ PP — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Path | `/members/<pk>/membership/<id>/convert/` (`members:convert_membership`) |
| Explored | 2026-11-26 |
| Side | **SHG only** |

## Entry

- Member detail → Options → **Convert to PP** / **Convert to GP**
- Permission: `MemberMembership.convert`

## Confirm page

- Summary: member, current type, plan, period, new type, linked payments retag list
- POST flips `program_type` + `membership_type`; updates linked payment types (+ refunds)
- Dates/plan unchanged; audit + activity log

## Note vs GymOWl

GymOWl has **no** Convert action — this is SHG-owned.
