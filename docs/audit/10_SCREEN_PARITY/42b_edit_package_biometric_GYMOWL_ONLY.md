# Edit Package modal + biometric linkage — GymOWl ONLY

| Field | Value |
|---|---|
| List path | `/membership-plan/list` |
| Modal | **Edit Package** (`MembershipPackageAdd` chunk) |
| Explored | 2026-11-29 |
| Method | Live UI (PT package `17869`) + Inertia `plan_list` props + JS chunk `MembershipPackageAdd-BnIOIH3b.js` |
| Safety | Modal opened read-only — **no Submit** |

## How to open

Row ⋮ → **Edit Package** (also **Delete**). Add uses the same modal shell with empty plan.

## Submit route

- POST Ziggy `admin.membership-plan.create` → `membership-plan/create-edit`
- Body = modal form state (`axios.post(route(...), { ...formState })`)
- On success: toast + Inertia revisit list filtered by `plan_type_id`

## Field inventory (labels → form `name`)

### Required / primary

| UI label | Input name | Sample (plan 17869 PT 2M) | Notes |
|---|---|---|---|
| Plan Name* | `name` | `Personal Training` | text |
| Plan Type* | `plan_type_id` | `2` = Personal Training | options from Inertia `plan_types` (1 GT … 5 Transformation) |
| Actvities* | `actvities` | `["5"]` = Personal Training | multi-select; options from `activites` (typo in API) |
| Plan Timing* | `plan_timing` | `1` = Regular Time | when `plan_timing==2`, shows Happy Hours From/To |
| Description | `description` | `2 Months` | textarea |
| Duration unit | `duration_type` | `1` = Months | radios: Hours=`3`, Days=`2`, Months=`1` |
| Duration* | `dur` | `2` | |
| Sessions* | `sessions` | `24` | |
| Rack Rate* | `rake_price` | `18000` | **list/screen price** |
| Base Rate* | `base_price` | `16000` | sell/default; can differ from rack |

### Optional policy

| UI label | Input name | Sample |
|---|---|---|
| Transfer Days | `transfer_days` | empty |
| Upgrade Days | `upgrade_days` | empty |
| Freeze Frequency | `freeze_frequency` | empty |
| Freeze Duration | `freeze_duration` | empty |
| Sold limit | `is_sold_limit` + `sold_limit` | unchecked / 0 |

### Session Days* (access schedule)

| UI | Input names | Sample (17869) |
|---|---|---|
| All Days | `all_day` | unchecked (checking sets Mon–Sun) |
| Mon…Sun toggles | `monday`…`sunday` | Mon, Wed, Fri on |
| Per-day In/Out | `{day}_from`, `{day}_to` | `06:00`–`22:00` |

Inertia stores enabled days as nested objects, e.g.:

```text
mon: { id, plan_id: 17869, session_day_id: 2, from_time: "06:00:00", to_time: "22:00:00" }
```

Happy Hours (only if Plan Timing ≠ Regular): `happy_hours_from`, `happy_hours_to` (defaults in chunk `13:00`…).

### Observed price pairs (PT list)

| Plan id | Sessions | Rack (`rake_price`) | Base (`base_price`) | List column Price |
|---|---|---|---|---|
| 17869 | 24 | 18000 | **16000** | ₹18000.00 |
| 15718 | 36 | 25000 | 25000 | ₹25000.00 |
| 15717 | 12 | 9000 | **6000** | ₹9000.00 |

## Biometric linkage — what the package form does **not** do

Evidence from `MembershipPackageAdd-BnIOIH3b.js`:

- **Zero** references to `biometric`, `device`, or `essl` in the Edit/Add Package chunk.
- Submit talks only to `admin.membership-plan.create`.

Biometric surfaces are **separate**:

| Surface | Ziggy / path | Role |
|---|---|---|
| Setting → Biometric | `admin.biometric.list` → `/biometric/list` | Device registry (create/update/delete) |
| Member → Biometric | `admin.members.biometric` → `/members/profile/biometric?id=` | Essl Block / Unblock / Add / Take FingerPrint |
| Sidebar “Biometric” | layout nav only (`profile/biometric`) | Not package-scoped |

### How they relate (inferred from UI boundaries)

1. **Package** defines catalogue + optional **weekday/time windows** (`session_day` rows) + session count + prices.
2. **Member sale** attaches a plan → membership validity / sessions.
3. **Biometric** enroll/block pushes the **member** (Client ID / emp code) to Essl devices — not a package↔device FK on this modal.
4. Session-day windows are the only package fields that look like **access scheduling**; whether Essl enforces them was **not** proven from this modal (no device API calls from package save path).

## JS / Inertia artifacts

- Component: `MembershipPackage/MembershipPackageList`
- Modal chunk: `/build/assets/MembershipPackageAdd-BnIOIH3b.js`
- List props used: `plan_list`, `plan_types`, `activites`, category counts

## Follow-on: Fresh Sale / Add Member vs punching machine (2026-11-29)

**Question:** Do package Session Days / In–Out times feed the Essl punching machine when adding a member and selecting a package?

**Answer from GymOWl evidence: No.**

| Check | Result |
|---|---|
| Fresh Sale page `Sale/FreshSale` (`FreshSale-5wBlKXa2.js`) | **0** hits for `session_day`, `from_time`, `mon_from`, `monday`, `plan_timing`, `essl`, `biometric`, `device`, `punch` |
| Plans passed into Fresh Sale | Only `{id, name, duration, price, is_disable}` — **no** day/time schedule on the sale payload surface |
| Package select on sale | Sets `gt_plan` / `pt_plan` (+ trainer + start date) only |
| Submit | `POST admin.sale.submit-fresh` → `members/profile/sale/submit-fresh-sale` with sale form fields (identity, plan ids, payment) — no session-day keys in form `name=` inventory |
| Device registry `/biometric/list` | Device row keys: `id`, `device_serial_no`, `device_type`, `device_model_no`, `is_biomax` — no plan/session fields; `BiometricAddUpdate` has **no** plan/session_day wiring |

Punching-machine actions stay on **Member Biometric** (`add-user-essl` / block / enroll) and are independent of Edit Package Session Days. Session Days remain catalogue/schedule metadata on the plan, not a sale→device timezone push in these admin SPA chunks.

Safety: Fresh Sale / biometric list inspected read-only; no sale submit, no device save.
