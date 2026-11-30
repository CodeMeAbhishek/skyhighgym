# Screen 25 — Membership Transfer

| Field | Value |
|-------|-------|
| GymOWl path | `/members/profile/transfer-membership?member_id=&membership_id=` |
| SHG path | `/members/<pk>/membership/<id>/transfer/` |
| Explored date | 2026-11-26 |
| Status | **Implemented** — T05 / T08 / T11 closed 2026-11-27 |

**Side inventories**

- GymOWl: [`25_membership_transfer_GYMOWL_ONLY.md`](25_membership_transfer_GYMOWL_ONLY.md)
- SHG: [`25_membership_transfer_SHG_ONLY.md`](25_membership_transfer_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|----|---------|--------|-----|-----|----------|
| T01 | Entry from membership Options → Transfer | Yes | Yes | — | keep |
| T02 | Page title **Transfer Plan** + member chrome | Yes | Transfer Plan + back | — | keep |
| T03 | Readonly source client + membership summary | Yes (full fields) | Summary alert | partial | keep summary |
| T04 | Transfer To search existing member | Yes | Yes (select + typeahead) | — | keep |
| T05 | Add New Member inline modal | Yes | Yes | — | **closed** 2026-11-27 |
| T06 | Prefill / edit start–end for destination period | Dates readonly on source; fee path separate | Editable start/end required, prefills | — | keep |
| T07 | Sessions transferred | Yes | No session model on GP | — | **skip** |
| T08 | Assigned trainer on transfer | Yes | Yes (Employee trainer) | — | **closed** 2026-11-27 |
| T09 | Transfer fee + payment mode + taxes + invoice | Yes | Yes (optional block) | — | **closed** 2026-11-27 |
| T10 | Move linked payments with period | Inferred with fee path | Yes (explicit) | — | keep |
| T11 | Transferred history surface | Profile **Transferred** tab | Member detail **Transferred** tab + list filter | — | **closed** 2026-11-27 |
| T12 | Dashboard Transfer KPI | Yes `N/N` | Yes `sales_transfers_n` | — | keep |

## Files touched (T05 / T08 / T11)

- `members/forms.py` — `TransferQuickMemberForm`; trainer on `TransferMembershipForm`
- `members/views.py` — trainer on destination create; `transfer_quick_add_member`; detail transferred context
- `members/urls.py` — `transfer_quick_add_member`
- `members/templates/members/membership_transfer_form.html` — Add New Member modal + trainer
- `members/templates/members/member_detail.html` — All / Transferred tabs

## Post-implement verification

| ID | Feature | Result | Notes |
|----|---------|--------|-------|
| T01 | Entry Transfer | **closed** | Options → Transfer |
| T02 | Transfer Plan shell | **closed** | Title + Back to member |
| T03 | Source summary | **closed** | From / type / plan / period / linked payments |
| T05 | Add New Member | **closed** | Modal: name, phone, gender, series → `allocate_reg_no` → selects Transfer To |
| T06 | Prefill dates | **closed** | Prefills source period |
| T08 | Trainer | **closed** | Sets `trainer` + `assigned_trainer` on destination |
| T09 | Fee / taxes / invoice | **closed** | Optional fee block; `TRANSFER` payment + invoice redirect |
| T11 | Transferred tab | **closed** | Member detail All / Transferred (away + in) |
| E2E | Transfer → existing + trainer + fee | **PASS** | See IDs below |
| E2E | Transfer via Add New Member | **PASS** | See IDs below |
| E2E | Transferred tab away / in | **PASS** | Source away; destination in |
| E2E | Overlap guard | **PASS** | Illegal overlap blocked; source stays Active |

### E2E IDs (2026-11-27, disposable UQ series — no PII)

| Role | Member pk | Reg | Membership | Notes |
|------|-----------|-----|------------|-------|
| From (existing path) | 39 | UQ-1 | shell mm42 | → Expired - Transferred |
| To (existing) | 40 | UQ-2 | dest mm52 | trainer=1 (UI Coach Ravi); payment 20 moved |
| Fee / invoice | — | — | payment 28 | ₹100 UPI TRANSFER; invoice `/members/40/payment/28/invoice/` (`SHGF/2026-27/11`) |
| From2 (inline path) | 41 | UQ-3 | shell mm43 | → Expired - Transferred |
| New (inline create) | 52 | UQ-5 | dest mm53 | phone +919031111005; trainer=1 |
| Overlap target | 42 | UQ-4 | mm44 Active | blocked receive |
| Overlap source | 53 | (UQ) | mm54 | stayed Active after blocked POST |

URLs checked:

- `/members/39/membership/42/transfer/`
- `/members/41/membership/43/transfer/` (+ `/transfer/add-member/`)
- `/members/39/` · `/members/40/` · `/members/41/` · `/members/52/` (Transferred tab)
- `/members/40/payment/28/invoice/`

### Ready for next screen?

- [x] Yes — T05 / T08 / T11 closed
