# Screen 25 — Membership Transfer — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Path | `/members/profile/transfer-membership?member_id=<id>&membership_id=<id>` |
| Explored | 2026-11-26; re-verified 2026-11-27 (T05 / T08 / T11 focus) |
| Side | **GymOWl only** — SHG not opened during this inventory |
| Evidence | Live UI on `admin.gymowl.in` (member 842372 / membership 1412005). No Submit / Add Member / save. |

## Entry points

| Control | Location | Notes |
|---------|----------|-------|
| **Transfer** | Active Membership row `more_vert` | Same menu as Edit / Delete / Freeze / Upgrade / Renew / Resale / Add-On Days / Print ID Card |
| Dashboard sales KPI | **Transfer** tile (`N / N Transfer`) | Paired count format like Upgrade; observe-only today |

Example open URL:

`https://admin.gymowl.in/members/profile/transfer-membership?member_id=842372&membership_id=1412005`

## Page chrome

- Title: **Transfer Plan**
- Left rail: same member profile nav (Edit Profile, Memberships, Follow Ups, Payment History, …)
- Source member header: name + Client ID + **Add to New Sale**

## Form — source member (read-only)

| Field | Observed |
|-------|----------|
| Client ID | Placeholder `23456`; disabled |
| Mobile Number* | Prefill; disabled |
| Email Address | Prefill; disabled |
| Date of Birth | Prefill `dd-mm-yyyy`; disabled |
| Anniversary Date | Empty; disabled |

## Form — Transfer Membership (`{membership_id}`)

Section title: **Transfer Membership (1412005 )**

| Field | Observed |
|-------|----------|
| Membership Name | Prefill package name (e.g. GYM WORKOUT); disabled |
| Duration | Prefill (e.g. 1 Month); disabled |
| Total Sessions | Prefill (e.g. 25); disabled |
| Session Transfered | Prefill (= total on sample); disabled |
| Start Date | Prefill; disabled |
| End Date | Prefill; disabled |
| Assigned Trainer | Custom dropdown showing current trainer (sample: “skyhigh gym”); control class includes `disabled` on this sample |

## Form — destination + payment (editable)

| Field | Observed |
|-------|----------|
| **Transfer To** | Search Member autocomplete |
| **Add New Member** | Opens inline create modal (not a separate route) |
| Payment mode radios | Online / Wallet / Cheque / Cash / Other (`payment_mode` 1–5) |
| Comment | Textarea (`todo_comment`) |
| Transfer Amount | `paid_amount` (₹) |
| Subtotal | Read-only |
| Discount | Shown as ₹0.00 |
| Surcharges | `sur_charge` |
| Payable Amount | Computed ₹ |
| Apply Taxes* | Checkbox + tax select; CGST/SGST/Total Taxes display |
| Invoice intent | **I want to make payment and generate invoice** |
| Primary CTA | **₹ x.xx Submit** (not clicked) |

### Add New Member modal (Cancel only — 2026-11-27)

Opened via **Add New Member**; closed via **Cancel** (no save).

| Field | Observed |
|-------|----------|
| First Name* | Text |
| Last Name* | Text |
| Mobile Number* | Text |
| Email Address* | Text |
| Gender* | Male / Female radios |
| Resident Address | Textarea |
| Actions | **Cancel** · **Add Member** (not clicked) |

## Related membership tabs (profile `/members/profile/memberships?id=…`)

| Tab | Columns (header) |
|-----|------------------|
| Active / Past / Upcoming | Membership ID · Name · Duration · Sessions · Start · End · Add On Days · Remark · Trainer · Status |
| **Transferred** | Membership ID · Name · Duration · Sessions · Start · End · Assigned Trainer · **User Name** |
| Freeze | Membership ID · Name · Duration · Sessions · Freeze Start/End · Frequency · Remark |

Transferred tab empty for sample member 842372 (headers only). Visible table confirms **User Name** column for counterparty.

## Flows (observe)

1. Profile Memberships → Active → `more_vert` → **Transfer** → Transfer Plan page.
2. Optionally **Add New Member** → fill → Add Member (not run) **or** Search Member in Transfer To.
3. Optional fee + payment mode + taxes → Submit (not run).
4. Aftermath expected elsewhere: membership leaves Active on source; appears under **Transferred**; destination gains period; dashboard Transfer KPI increments (inferred — not executed).

## Explicit non-goals this pass

- No Submit transfer, no Add Member save, no payment/SMS.
- Do not invent fee rules beyond UI labels (Transfer Amount defaults ₹0.00 on sample).

## Notes for SHG compare (path only — do not open SHG yet)

Prior SHG docs mention `members/<pk>/membership/<membership_pk>/transfer/` → `transfer_membership`. Inventory SHG in a separate note.
