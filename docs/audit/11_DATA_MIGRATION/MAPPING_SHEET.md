# GymOWl → SHG mapping sheet (no PII)

| GymOWl | SHG | Join |
|--------|-----|------|
| `members/get-list`.member_list / `members.xlsx` | `Member` | phone / client_id |
| GymOWl **Client Id** (= mobile) | `Member.client_id` + `DeviceUserMapping.device_user_id` (Door PIN) | 10-digit phone |
| — | `Member.reg_no` | SHG series `A`/`B`/…/`NUM`/`UQ` (import uses **A**; never phone, never `GYM#####`) |
| Plan Name (+ type) | `MembershipPackage` | plan name |
| `memberships (1).xlsx` Membership ID | `MemberMembership` | membership_id → member via phone/client_id |
| `sale_report (1).xlsx` Invoice Number | `PaymentHistory.invoice_number` (+ `PaymentInvoiceLine` for duplicate Bill Nos) | phone/client_id |
| `enquiry_open.xlsx` / `enquiry_closed.xlsx` (or `enquiry.xlsx`) | `Lead` (`gymowl_enquiry_id`, open→New / closed→Closed) | enquiry ID |
| `followups.xlsx` | `LeadFollowUp` only for CRM “Enquiry” rows; **does not** create leads for Renewal/Expired/Birthday | phone → existing lead |
| `expense.xlsx` | `Expense` | amount/date |
| `master/get-staff-list` | (future Employee load) | staff JSON |
| `emp_attendance_report.xlsx` | `Employee` + `StaffShift` | staff name / phone |
| Membership `Add on Days` | `MemberMembership.add_on_days` (counter; end date already from Excel) | membership id |
| Membership Status Active/Past | `MemberMembership.status` ACTIVE/EXPIRED | membership id |
| Assigned Trainer | `Employee` + `assigned_trainer` / `trainer` FK | trainer name |
| Sale Types | `PaymentHistory.payment_type` (+ notes for Closed By / Handle By) | invoice |
| Devices | deferred when HTML shell | — |

### Completeness backfill

```bash
py -3 manage.py backfill_gymowl_export_fields --run RUN_<ts>
```

Brings in fields that were in Excel but skipped on the first load (add-ons, status, trainers, emp attendance, payment sale metadata, member email/DOB/gender).

Soft-deleted GymOWl users excluded when `deleted_at` present in JSON.

## Identity rules

- **Reg No** = paperwork / list / invoice label (`allocate_reg_no`). Not sent to biometric devices.
- **Client ID / Door PIN** = what eSSL asks for = 10-digit mobile. Excel `Client Id` often blank → fall back to phone digits.
- FK links in SHG use **`Member.pk`**, not `reg_no`. Remapping Reg Nos does not break memberships/payments.

## Join graph

```
phone / client_id (10 digits)
  → Member (reg_no A-series, client_id, phone)
       → MemberMembership (via member_id; GymOWl membership id stored)
       → PaymentHistory (via member_id; invoice_number; duplicate bills → PaymentInvoiceLine)
       → DeviceUserMapping (device_user_id = Door PIN)
  → Lead (by phone) → LeadFollowUp
Expense: standalone (amount/date)
Emp attendance: normalized only until Employee import exists
```

## Fix command (post-import)

```bash
py -3 manage.py fix_gymowl_reg_and_client_id --dry-run
py -3 manage.py fix_gymowl_reg_and_client_id
```

Remaps legacy `GYM…` → `A1…An`, fills `client_id`, ensures device mappings.
