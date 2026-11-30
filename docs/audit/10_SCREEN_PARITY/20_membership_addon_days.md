# Screen 20 — Membership Add-On Days

| Field | Value |
|-------|-------|
| GymOWl path | Memberships → row menu → modal → `POST membership/addon-date-days` |
| SHG path | `/members/<pk>/membership/<membership_pk>/addon-days/` |
| Explored date | 2026-11-26 |
| Status | **Implemented** — add + remove + history column |

Separate inventories: `20_membership_addon_days_GYMOWL_ONLY.md`, `20_membership_addon_days_SHG_ONLY.md`.

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|----|---------|--------|-----|-----|----------|
| A01 | Entry from membership row | Yes | Yes | — | **closed** |
| A02 | Add-on form (days + remark + Days/Months) | Modal | Page | — | **closed** |
| A03 | Extends end date, no payment | Yes | Yes | — | **closed** |
| A04 | Persist add_on_days (+ remark) | Yes | Counter + notes | — | **closed** |
| A05 | Show Add On Days on membership list | Yes | Add-on column | — | **closed** |
| A06 | Remove add-on days | Modal + API | Remove on same page | — | **closed** |
| A07 | Add on By staff attribution | Yes | Form label + audit log | — | **closed** |

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| A01 | **closed** | Row CTA Add-On Days |
| A02–A04 | **closed** | UI E2E: membership 33 +3 days → end `2027-03-04`, counter 3, remark in notes |
| A05 | **closed** | History shows `3d` / end `04-03-2027` |
| A06 | **closed** | Remove → end `2027-03-01`, counter 0 |
| A07 | **closed** | Read-only **Add on By:** signed-in staff name on form (GymOWl parity) |

GymOWl re-check (2026-11-28, read-only): Memberships list ⋮ → **Add-On Days** still shown for Ginisha Ratnani (past/expired end date) and Sandip’s second row. Modal shows Add on Days*, Remark, Days/Months, **Add on By: AJAY PATHAK**. No submit.

SHG aligned: Options → Add-On Days visible on expired (non-transferred) rows; form shows Add on By.

### Ready for next screen?

- [x] Yes — lifecycle menu on this thread is largely covered; suggest Print ID Card or enquiry-resale / form-shell GST polish next
