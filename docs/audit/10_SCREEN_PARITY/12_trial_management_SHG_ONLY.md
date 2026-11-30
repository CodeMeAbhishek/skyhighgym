# Screen 12 — SHG Trial Management (CRM hub) ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Path | `/crm/trials/` |
| Explored | 2026-11-24 (post-build UI) |
| Side | **SHG only** |

## Nav

- Business Setting ▾ → **Trial Management**

## Hub

- KPI chips: Booked / Pending confirm / Confirmed
- Filters: search, confirmation, assignee
- Table: Name, Phone, Confirmed, Assignee, Status, Created, Open / Confirm
- Empty: link to Add enquiry
- Add enquiry + Enquiry filter (trial_booked=yes) CTAs
- Confirm POST flips `Lead.trial_confirmed`
