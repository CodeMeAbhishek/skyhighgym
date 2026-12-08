# Data-model gap — GymOWl (inferred) vs SHG (current)

| Field | Value |
|---|---|
| Date | 2026-11-26 |
| GymOWl source | [`../02_EXISTING_SOFTWARE/GYMOWL_INFERRED_DATA_MODEL.md`](../02_EXISTING_SOFTWARE/GYMOWL_INFERRED_DATA_MODEL.md) (API/DTO inferred — not proven DDL) |
| SHG source | `members/models.py`, `crm/models.py`, `classes/models.py` |
| Note | Older [`FUNCTIONAL_GAPS.md`](FUNCTIONAL_GAPS.md) is **stale**; this file reflects code as of this date |

## Architecture difference (keep ours)

| Topic | GymOWl | SHG | Verdict |
|---|---|---|---|
| Identity | Single `users` table for members + staff + admins | Separate `Member`, `Employee`, `auth.User` + `UserRole` | **Keep SHG** — cleaner, safer |
| Tenancy | `gym_id` / `master_gym_id` / branches | Single-gym brand settings | **Keep single-gym** unless you productize multi-branch |
| Soft delete | `deleted_at` on users | Hard delete / inactive flags (member has no soft-delete) | Optional SHG add |
| RBAC | Spatie roles pivot | `Role` + `UserRole` + `PermissionMatrix` | **Parity enough** |

Do **not** merge Member into User just to look like GymOWl.

---

## Coverage matrix

| Domain | GymOWl | SHG today | Gap |
|---|---|---|---|
| Member profile (name split, DOB, marital, emergency, GST, vax/Aadhaar docs, client_id, referral) | Yes | Yes (form parity F01–F11, F25) | Low — polish only |
| Packages by category (GT/PT/Group/Transform/…) | 5-tab sale cart | `MembershipPackage` + categories + analytics | **Medium** — no multi-plan single invoice |
| Membership period + trainer + addon days | Yes | `MemberMembership` + trainer FKs + add_on_days | Low |
| Freeze / unfreeze | First-class + config min/max days | `is_suspended` / `STATUS_FROZEN` fields exist; **no freeze URL/UI/config** | **High** |
| Transfer | Yes | Model + `transfer_membership` view | Medium — surface in 360° profile menus |
| Upgrade / resale | Yes | Transfer/renew exist; **upgrade count hardcoded 0**; no dedicated upgrade flow | **High** |
| Payments + GST + coupon + due date + invoice # | Yes | `PaymentHistory` rich fields | Low–medium — post-edit invoice/payment date, due extend |
| Payment installment log | `payment-log` lines | Multiple `PaymentHistory` rows / rem_amount | Medium — clearer installment UX |
| Enquiry / lead + trial + follow-up convertibility | Yes | `Lead` + `LeadFollowUp` parity largely done | Low |
| Trial **slot** management (bookable slots) | `/trial/*` slots | Trial flags/dates on Lead + `crm/trials/` hub | Medium — not GymOWl slot calendar |
| Facility **slots** (non-trial) | `/slots/*` | Missing | **High** if you sell timed slots |
| Group classes + bookings | Yes | `GroupClass` + `ClassBooking` | Low–medium |
| Group / family parent membership | Parent-child membership APIs | Missing | Medium |
| Devices + attendance ingest | Biometric CRUD + ESSL push/block | `Device`, `PunchLog`, `Attendance*`, unmapped PINs | Medium — **no UI block/unblock/push-to-device** |
| Employees + shifts + access | Unified users + access control | `Employee`, `StaffShift`, permission matrix | Medium — commission / trainer-of-month |
| Expenses | Yes | `Expense` | Low |
| Coupons | Yes | `Coupon` | Low |
| Diet / workout plans | Day-keyed workout detail; diet assign | `MemberPlan` (Groq-backed) | Medium — structure differs; day-grid workout editor weaker |
| Report cards / body metrics | Yes | `MemberReportCard`, `MemberBodyProfile` | Low |
| Feedback module | Sidebar item | Missing | Medium |
| SMS bulk + SMS report | Yes | WhatsApp logs; no SMS report twin | Medium (product: WhatsApp-first is fine) |
| Config freeze policy | `minimum_freeze_days` etc. | Missing model | **High** with freeze UI |
| Multi-branch / multi-gym admin | Yes | Out of scope for single site | Skip / defer |

---

## What we’re missing (prioritized build list)

### P0 — Membership lifecycle (data mostly ready; productize)

1. **Freeze / unfreeze UI + policy**
   - Wire `is_suspended` / dates to staff actions on membership
   - Add `FreezePolicy` (or CRM/settings fields): min/max freeze days, frequency (GymOWl config keys)
2. **Upgrade plan flow**
   - New sale line from package → adjust dates/price; stop leaving `sales_upgrades_n = 0`
3. **Resale** (sold again after lapse) as distinct from renew — if ops need GymOWl’s three sale modes

### P0 — Sale cart (true F13)

4. **Multi-plan on one invoice**
   - Today: one package per wizard/renew
   - GymOWl: `gt_plan_id` + `pt_plan_id` + `fitness_plan_id` + `trans_plan_id` on one submit
   - Build: invoice with **N line items** (each → `MemberMembership` + shared `PaymentHistory` / invoice_number)

### P1 — Hardware & ops

5. **Device command surface** — block / unblock / enroll member on eSSL from member profile (APIs may already exist on Fly side; SHG UI missing)
6. **Member 360° action menu parity** — Freeze, Transfer, Upgrade, Renew, Resale, Vaccination, Follow-up in one row/profile menu (several backends exist piecemeal)

### P1 — Scheduling

7. **Trial slot calendar** (optional upgrade of `crm/trials/`) — capacity, time windows, interest status like GymOWl `/trial/*`
8. **Facility slots** only if Skyhigh sells timed non-class slots; else skip

### P2 — Nice / later

9. Soft-delete members (`deleted_at`) instead of hard delete  
10. Family / group parent membership  
11. Feedback module  
12. PT commission report (needs commission field on `Employee`)  
13. Health assessment entity/tab  
14. Member notes table (vs free-text only)  
15. Multi-gym — **only if** you leave single-tenant SHG

---

## What SHG already has that GymOWl inference doesn’t emphasize

- Explicit **`client_id` + DeviceUserMapping`** with door PIN = 10-digit mobile (not Reg No)  
- **Punch ingest** pipeline + unmapped PIN hub  
- **WhatsApp** reminder/birthday/invoice paths  
- **Cloudinary** member photos  
- **Audit / activity / payment audit** logs  
- **Backup** events  
- Separated CRM (`Lead*`) vs member ledger  

Lean into these as SHG advantages rather than cloning GymOWl’s mega-`users` table.

---

## Suggested build order (next 4–6 sprints)

| Sprint focus | Outcome |
|---|---|
| 1 | Freeze policy + freeze/unfreeze UI on membership |
| 2 | Upgrade (+ surface Transfer/Renew/Freeze in profile/row menus) |
| 3 | Multi-plan invoice / line items (F13 real) |
| 4 | Device block/unblock + enroll actions in UI |
| 5 | Trial slot calendar **or** Feedback — pick by owner priority |
| 6 | Soft-delete + family membership if still needed |

---

## Ready questions for product (not blockers for sprint 1)

1. Multi-plan cart: must GT+PT land on **one tax invoice**, or is sequential renew enough?  
2. Freeze: calendar days vs session-based?  
3. Slots: does Skyhigh sell facility slots beyond group classes + trials?
