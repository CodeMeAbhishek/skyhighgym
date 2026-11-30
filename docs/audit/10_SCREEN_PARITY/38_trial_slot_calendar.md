# Screen 38 — Trial Slot Calendar (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/trial/list` (+ `/trial/slot-member-list`) |
| SHG path | `/crm/trials/` hub + `/crm/trials/slots/` |
| Explored | 2026-11-27 |
| Status | **Implemented** — prospect/enquiry funnel |

**Side inventories:**

- GymOWl: [`38_trial_slot_calendar_GYMOWL_ONLY.md`](38_trial_slot_calendar_GYMOWL_ONLY.md)
- SHG: [`38_trial_slot_calendar_SHG_ONLY.md`](38_trial_slot_calendar_SHG_ONLY.md)

## Product rule

**Trials are pre-join only.** A person is a Lead/Enquiry → books a Trial slot → later **Convert YES** (admission) or **Convert NO** (Lost / Not Interested). Never book an existing Member into a trial slot.

```mermaid
flowchart LR
  A[Lead / Enquiry] --> B[Book Trial slot]
  B --> C[Confirm on Lead]
  C --> D{Convert?}
  D -->|YES| E[Admission / Member]
  D -->|NO| F[Lost / Not Interested]
  A -.->|optional skip trial| E
```

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| TS01 | Create New slot | Yes (modal) | `/crm/trials/slots/add/` range create | implement | **closed** |
| TS02 | List / date filter | Yes | Week strip + day agenda | implement | **closed** |
| TS03 | Book prospect into slot | slot-member-list | Book enquiry on slot detail | implement | **closed** |
| TS04 | Capacity / full | Implied | Capacity + hard reject overbook | implement | **closed** |
| TS05 | Confirm status | trial-status API | Existing `trial_confirm` on Lead | wire | **closed** |
| TS06 | Deactivate / delete | delete-slot POST | Soft deactivate + warning | implement | **closed** |
| TS07 | Public self-serve | Unknown | — | defer | **deferred** |
| TS08 | Facility Slot Management | `/slots/*` | — | out of scope | **deferred** |

Closes deferred **TR03** from [`12_trial_management.md`](12_trial_management.md).

## Implementation

- Models: `TrialSlot`, `TrialBooking` (FK → **Lead** only) in `crm/models.py`
- Migration: `crm/migrations/0008_trial_slot_calendar.py`
- Views: `trial_slot_calendar`, `trial_slot_add`, `trial_slot_detail`, `trial_slot_toggle`, `trial_booking_cancel`
- Templates: `trial_slot_calendar.html`, `trial_slot_form.html`, `trial_slot_detail.html`; hub + lead detail copy updated
- Tests: `crm/tests/test_trial_slot_calendar.py`

## How to create a slot and book

1. Business Setting → **Trial Management** → **Prospect trial slots** (or `/crm/trials/slots/`)
2. **Create slots** — activity, interval, times, date range, capacity, optional trainer
3. Open a slot → **Book trial for enquiry** (select open Lead; converted members are excluded)
4. Confirm / Unconfirm on the lead (hub, slot detail, or lead detail)
5. Later: **Convert to Member** (YES) or set status **Lost** / **Not Interested** (NO)

## Post-implement E2E matrix

Evidence: `crm.tests.test_trial_slot_calendar` + `crm.tests.test_trial_funnel_e2e` (12 OK, 2026-11-27); live ORM re-run same day on real DB (leads 7/8/9 → members 37/38); browser: Converted lead `/crm/leads/7/` shows member link; Lost lead `/crm/leads/8/` has no member.

**Product answer:** Trials are Lead/enquiry only. Flow is **Lead → (optional) Trial book/confirm → later Convert YES (member) or Convert NO (Lost / Not Interested)**. Conversion is not tied to the trial day — it can happen later. Skipping trial and converting directly is also YES.

| Case | Result | Notes / URL |
|---|---|---|
| A. Create new lead/enquiry | **PASS** | Lead create + Walk-in source; phone unique |
| B. Book lead into trial slot | **PASS** | `POST /crm/trials/slots/<id>/` → `trial_booked` + TrialBooking |
| C. Confirm / Unconfirm / re-confirm on lead | **PASS** | `POST /crm/trials/<pk>/confirm/` cycle |
| D. Convert YES → member | **PASS** | Convert page 200; `mark_lead_converted` → status Converted + member link |
| E. Convert NO → Lost, no member | **PASS** | `set_lead_status` → Lost; Member count unchanged |
| F. Lead without trial can still convert | **PASS** | `/crm/leads/<id>/convert/` OK when `trial_booked=False` |
| G. Existing member blocked as trial prospect | **PASS** | Converted leads omitted from book select; POST rejected |
| H1. Full slot cannot overbook | **PASS** | Capacity 1 → second book stays 200, count stays 1 |
| H2. Empty calendar empty-state | **PASS** | Browser: “No prospect trial slots this week” + prospect copy |
| H3. Rebook lead moves to new slot | **PASS** | Prior booking → cancelled; new slot booked |
| H4. Deactivate slot with bookings | **PASS** | Soft deactivate + warning; bookings retained |
| H5. Past vs future slots | **PASS** | `is_past` True for yesterday; Past badge in agenda |
| H6. Hub + enquiry detail consistent | **PASS** | Hub lists booked lead; detail shows “Prospect trial” block |

## Post-implement verification

| ID | Status | Notes |
|---|---|---|
| TS01–TS06 | closed | Calendar + book + confirm + deactivate |
| TS07–TS08 | deferred | Self-serve / facility slots |
| TR03 (screen 12) | closed | Points here |

## Deferred

- Public / self-serve prospect booking
- GymOWl-style interest statuses beyond confirm
- Facility `/slots/*` (non-trial)
- SMS/WhatsApp trial reminders
