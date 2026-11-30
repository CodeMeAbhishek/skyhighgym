# Screens 05+ — Remaining nav (batch close)

Explored against GymOWl sidebar; SHG status after this parity pass.

| # | Screen | GymOWl | SHG | Status |
|---|---|---|---|---|
| 05 | Membership Packages | `/membership-plan/list` | `/members/packages/` | Closed — existing CRUD; re-verify OK |
| 06 | Memberships | `/membership/list` | `/members/memberships/` | Closed — new dedicated list |
| 07 | Workout Card | `/workout/public-list` | `/members/workout-cards/` AI hub + per-member plans | Closed — AI replace (templates deferred; see `07_workout_card.md`) |
| 08 | Membership Analytics | `/membership-anlytics/list` | `/members/membership-analytics/` standout KPIs (REA 2026-11-25) | Closed — see `08_membership_analytics.md` |
| 09 | Feedback | `/feedback/list` | Missing | **Skipped** (2026-11-24 — user) |
| 10–19 | Reports | many | sales, balance-due, expired, attendance + payments hub + report cards | Closed core + Members Report Card (see `10_member_report_card.md`); Due Membership **deferred** — covered by Renewal (see `11_due_membership.md`); SMS/PT/coupon/referral deferred |
| 20 | DietPlan | `/diet/public-list` | `/members/diet-plans/` AI diet hub | Closed — AI split from workout (templates deferred; see `09_diet_plan.md`) |
| 21–22 | Employees / Attendance | `/employees/*` | `/members/staff/`, shifts | Closed — existing |
| 23 | Payments | `/payment/list` | `/members/payments/` | Closed — new hub (see 23_payments.md) |
| 24 | Expenses | `/expenses/list` | `/members/expenses/` | Closed — new module (see 24_expenses.md) |
| 25 | WhatsApp Web | `/whatsapp` | Per-member WA helpers | Observe-only / skip session |
| 26 | Slot Management | gated | Skip | Skip |
| 27–29 | Coupon / Trial / Classes | various | Classes = deep parity (see `14_group_classes.md`); Trial = CRM hub (`12_trial_management.md`); Coupon = full hub (`13_coupon_management.md`) | Closed (calendar/slots/self-serve deferred; OTP catalog export deferred) |
| 30–32 | Biometric / Gym Details | `/biometric/list` | `/members/devices/` + admin | Closed staff device list |

## Post-implement verification

- Payments + Expenses + Memberships + Devices opened on SHG after implement.
- GymOWl Payments/Expenses/Biometric compared at feature level (list + filters + totals); SHG covers daily ops.
- Deferred items explicitly labeled for later screen turns.

### Ready for next full-depth pass on deferred modules?

- [x] Yes (when prioritized)
