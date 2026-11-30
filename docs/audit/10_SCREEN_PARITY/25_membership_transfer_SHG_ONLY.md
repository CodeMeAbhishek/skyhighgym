# Screen 25 — Membership Transfer — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Path | `/members/<pk>/membership/<membership_pk>/transfer/` (`members:transfer_membership`) |
| Explored | 2026-11-26; re-verified + implemented 2026-11-27 (T05 / T08 / T11) |
| Side | **SHG only** |
| Evidence | Live UI + E2E disposable members (UQ-1…); forms/views/templates listed in parent note |

## Entry points

| Control | Location |
|---------|----------|
| **Transfer** | Member detail → membership row Options dropdown |
| Guard | Hidden when already transferred / expired-transferred |
| Permission | `MemberMembership.change` |

## Page (post-implement)

- Title: **Transfer Plan** + Back to member
- Source summary: From / type / plan / period / linked payments
- **Transfer To** filter + select
- **Add New Member** modal (name, phone, gender, registration series) → AJAX create → selects Transfer To
- **Assigned trainer** (optional Employee trainers)
- Start / End (prefill source)
- Optional transfer fee / payment method / taxes / invoice / comment
- Submit **Transfer membership**

## Member detail

- Membership History tabs: **All** | **Transferred**
- Transferred pane: **Transferred away** + **Transferred in** tables (counterparty link, trainer, when)

## Backend

- Source: `transferred_to` / `transferred_at` / `transferred_by`
- Destination: new period with `transferred_from`; `trainer` + `assigned_trainer` set from form
- Linked payments move; optional `TRANSFER` fee + invoice
- Quick add: `transfer_quick_add_member` uses `allocate_reg_no`
- Overlap via `find_same_type_overlap` (excludes transferred shells)
