# Screen 38 — SHG Trial Slot Calendar ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (local) |
| Paths | `/crm/trials/` (hub); slots under `/crm/trials/slots/` (added this track) |
| Explored | 2026-11-27 |
| Side | **SHG only** |

## Product rule (SHG)

**Trials are pre-join only.** Bookings attach to **Lead / Enquiry / prospect / walk-in**, never to an existing `Member` record.

Funnel:

1. Person added as Lead/Enquiry  
2. Book / attend Trial slot  
3. Later: **Convert YES** (admission) or **Convert NO** (Lost / Not Interested) — conversion is separate from trial confirm  

## Pre-implement inventory (hub already shipped — screen 12)

| Area | What exists |
|---|---|
| Nav | Business Setting → Trial Management → `/crm/trials/` |
| Hub | Lists `Lead` with `trial_booked=True`; KPIs; search; Confirm/Unconfirm |
| Enquiry | Lead form trial dates/flags; inquiry intake (walk-in) |
| Convert YES | `crm:convert_lead` → member add prefill → `mark_lead_converted` |
| Convert NO | Status **Lost** / **Not Interested** via `set_lead_status` |
| TrialSlot | **Missing** before this track |
| Calendar | **Missing** |
| Book lead into slot | **Missing** |

## Post-implement inventory (this track)

| Feature | SHG |
|---|---|
| TrialSlot model | date/time, capacity, optional trainer, activity type, is_active |
| Create slots | Range expand (interval + start/end date) like Group Classes |
| Week/day agenda | Simple week strip + day list (no third-party calendar) |
| Book prospect | Select **enquiry/lead** into slot; rejects converted members |
| Capacity full | Clear error; no silent overbook |
| Deactivate | Soft deactivate; warning if prospect bookings exist |
| Confirm | Existing `trial_confirm` on lead |
| Copy | “Prospect trial” / “Book trial for enquiry” — not “Member trial” |
| Empty states | No slots / no bookings / filters miss |

## Explicitly rejected

- Booking a trial against an existing Member profile  
- Requiring Member to create a trial booking  
