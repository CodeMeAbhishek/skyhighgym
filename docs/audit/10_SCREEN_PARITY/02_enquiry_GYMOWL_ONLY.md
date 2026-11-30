# Screen 02 — GymOWl Enquiry ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/enquiry/list?enq_type=0` |
| Explored | 2026-11-24 (REA MCP + passive CDP) |
| Side | **GymOWl only** — SHG not opened during this inventory |
| Evidence | `docs/audit/07_EVIDENCE/EV-REA-021-GYMOWL-ENQUIRY.json` |

## Page chrome

- Title: **Enquiry**
- Primary CTA: **Add Enquiry** (opens modal — labels captured; **not submitted**)

## Pipeline KPI cards (clickable)

| Card | Observed |
|---|---|
| Open Enquiry | 3 |
| Closed Enquiries | 624 |
| Not Interested | 0 |
| Call Done | 0 |
| Call Not Connected | 0 |
| Enquiry Ratio | present (no count in a11y name) |

## Filters / search / date

- Filters: **Handled By**, **Lead Type**, **Trial Booked**, **Select gender**, **Follow up**
- Date range control (`calendar_month_icon` / `dd/mm/yyyy`)
- **Apply**, **Clear**
- **Search** textbox
- Bulk strip: **Assign Trainer** + Select Option + **Submit**
- **Generate XLS Report**
- **Enquiry / Send SMS** control present (SMS count observed in prior captures — mutation **not** invoked)

## Table columns

1. Enquiry No.
2. Enquiry Date
3. Name & Mob. No.
4. Trial Booked
5. Trial Confirmation
6. Handle by
7. Lead Type
8. Remark/Summary
9. Created By
10. Action (`more_vert`)

## Pagination

- Previous / numbered / Next
- Rows per page (observed 5)

## Add Enquiry modal fields (read-only open → Escape)

**Personal Info:** First Name*, Last Name*, Mobile Number*, Email, Landline, Gender*, Marital Status, Birth Date, Anniversary Date, Residential Address  

**Professional Info:** Occupation, Job Profile, Company Name, Emergency Contact Person/Number  

**Gym Info:** Commitment Date, Where did you hear about us?, Currently exercising?, Current Activities, Dropout Reason, Health challenges?, Fitness Goal, Gym Services*, Book a Trial + Schedule Start/End Trial*, Assign To (trainer), Lead Type*, Personality Type, Member/Employee Referral, Budget per month, Other Referral, Remarks / Summary, Submit  

## Row actions (from loaded SPA assets — menus not force-mutated)

REA resource inventory on this page includes dedicated modules:

- `EnquirySale-*.js` → Sale Enquiry
- `EnquiryAddUpdate-*.js` → Edit / Add
- `EnquiryScheduleFolloup-*.js` → Schedule Follow Up
- `EnquiryCallNotConnected-*.js` → Call Not Connected
- `EnquirySms-*.js` → SMS
- `EnquiryDelete-*.js` → Delete
- Plus pipeline states: Not Interested, Call Done (cards + filters)

## Flows observed (read-only)

1. Land Open Enquiry list (`enq_type=0`) → KPI cards + filters + table.
2. Open Add Enquiry modal → field inventory → close without save.
3. Row `more_vert` present on each row (menu item labels deferred to SPA module names above; no save/delete/SMS clicked).

## Explicitly NOT done

- No SHG browser use this pass
- No GymOWl Submit / SMS / Delete / Sale conversion
