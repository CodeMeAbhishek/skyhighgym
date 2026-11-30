# Screen 40 — Enquiry + Follow Up deep compare (client ease)

| Field | Value |
|---|---|
| GymOWl | [`40_leads_followups_deep_GYMOWL_ONLY.md`](40_leads_followups_deep_GYMOWL_ONLY.md) |
| SHG | [`40_leads_followups_deep_SHG_ONLY.md`](40_leads_followups_deep_SHG_ONLY.md) |
| Explored | 2026-11-28 |
| Prior closed matrix | `02_enquiry.md`, `03_follow_up.md` (list parity mostly closed; several UX verbs deferred) |

## Verdict (client-friendliness for long-time GymOWl users)

**GymOWl’s desk flow is more familiar for this client** — one Enquiry list with modal add + row verbs, and one giant Follow Up work queue (enquiry + birthday/expiry/renewal) with Done / Edit Response / History.

**SHG is already close on Enquiry structure** (pipeline cards, filters, sale/edit/status/export) and in some places **clearer** (Overdue / Due today / Upcoming, Quick Inquiry, explicit delete permission, resale on row). The friction for a GymOWl-trained front desk is mostly **interaction shape**, not missing core CRM objects:

1. Add = full page (they expect modal-on-list)  
2. Schedule Follow Up = jump to lead detail (they expect list modal)  
3. Follow Up page ≠ GymOWl’s unified automation queue (SHG splits CRM queue vs Dashboard renewal hybrid)  
4. No Response/History before Done  
5. Permissions = coarse Lead CRUD vs GymOWl verb matrix (Sale / Schedule / SMS / Followup Done / …)

**Is matching their flow possible?** **Yes** for UX/verbs on top of existing SHG models; **partially** for true GymOWl-scale Follow Up without extending beyond `LeadFollowUp` (member birthday/expiry tasks need a shared follow-up entity or keep expanding the Dashboard hybrid into `/crm/follow-ups/`).

Recommended product stance if ease-of-transition wins: **GymOWl-shaped chrome + SHG clarity** (keep Overdue/Today sections; add Response modal; modal add/schedule; merge dashboard renewal/birthday into Follow Up list; verb-level Access Levels).

## Feature matrix

| ID | Area | GymOWl | SHG | Client ease | Feasibility | Suggest |
|---|---|---|---|---|---|---|
| LF01 | Pipeline KPI cards | Yes | Yes | Match | Done | Keep |
| LF02 | Add Enquiry | Modal on list | Full page + Quick Inquiry | GymOWl wins familiarity; Quick Inquiry helps SHG | High — Bootstrap modal reuse lead form | Align modal **or** keep Quick Inquiry as primary walk-in |
| LF03 | Edit Enquiry | Modal/row | Full page | Slight GymOWl | High | Optional modal edit |
| LF04 | Delete Enquiry | SPA module; not on open menu; Access Control lacks explicit Delete | Confirm page; Staff no delete | SHG clearer for admins | Done | Keep SHG delete; expose in More if Admin |
| LF05 | Sale / Convert | Sale Enquiry | Sale Enquiry + Resale | SHG richer | Done | Keep |
| LF06 | Status stamps | Row menu | Row menu + long status list | GymOWl cleaner (fewer items) | High | Cap More menu to named statuses |
| LF07 | Schedule FU from list | Modal fields Date/Type/Convertibility/Comments | Link to detail `#follow-ups` | **GymOWl much friendlier** | High | List modal POST `add_follow_up` |
| LF08 | Bulk assign / SMS | Yes (perms) | No | GymOWl | Medium | Defer SMS; optional bulk assign |
| LF09 | Export | XLS (+ OTP asset) | Excel export (search-only filters) | Near match; SHG weaker filter pass-through | High | Pass list filters into `lead_export` |
| LF10 | FU list scope | Enquiry + member automations (~2k) | Lead follow-ups only | **GymOWl matches daily desk** | Medium — unify Dashboard hybrid into `/crm/follow-ups/` | Implement shared queue |
| LF11 | FU filters | Type, Convertibility, Status, Assigned, Allocate To Me | Mine / All only | GymOWl | High | Add filters |
| LF12 | FU Done | Done + Edit Response + History | Mark done only | **GymOWl** | High — fields already on model | Response modal then complete |
| LF13 | Convertibility on FU | First-class column + response modal | On model; weak on queue UI | GymOWl | High | Show column + edit in response |
| LF14 | Permissions | Verb matrix ENQUIRIES / FOLLOWUPS | Lead view/add/change/delete/export/manage | GymOWl finer staff control | Medium — extend Access Levels | Map verbs → Lead actions |
| LF15 | Auto birthday/expiry FU | Built into FU list | Catalog intent; not in CRM queue | GymOWl | Medium–Hard | Job + polymorphic follow-up or dashboard merge |

## Feasibility summary

```mermaid
flowchart TB
  subgraph easy [High - UX reshape]
    ModalAdd[Modal Add Enquiry]
    SchedModal[List Schedule Follow Up modal]
    RespModal[Edit Response + History]
    FuFilters[FU filters + Allocate To Me]
  end
  subgraph med [Medium - data unify]
    SharedQueue[Follow Up = CRM + renewal + birthday]
    VerbPerms[Access Level verbs]
  end
  subgraph hard [Harder / later]
    SMS[Bulk enquiry SMS]
    AutoJobs[Full GymOWl automation parity]
  end
  ModalAdd --> SchedModal --> RespModal
  SharedQueue --> AutoJobs
```

## Post-implement verification (2026-11-28)

| ID | Result |
|---|---|
| LF02 Add modal | **closed** — `#addEnquiryModal` on list; full page fallback |
| LF03 Edit | Partial — full page retained (modal add prioritized) |
| LF04 Delete in More | **closed** — Admin delete in trimmed More menu |
| LF06 Named statuses only | **closed** |
| LF07 Schedule FU modal | **closed** — list modal → `add_follow_up` + `next` |
| LF08 Bulk assign | **closed** — checkboxes + Assign strip; SMS still deferred (verb fallback only) |
| LF09 Export filters | **closed** — `_apply_lead_list_filters` |
| LF10 Unified queue | **closed** — CRM + renewal + birthday + expired via `followup_queue.py` |
| LF11 FU filters | **closed** — type / convertibility / mine / allocate_to_me |
| LF12 Response + Done | **closed** — `follow_up_response` + History → lead interactions |
| LF13 Convertibility column | **closed** |
| LF14 Verb permissions | Partial — EXTENDED_FALLBACK verbs map to Lead `change`; Access Level UI checkboxes deferred |
| LF15 Birthday/expired | **closed** — synthetic rows + session dismiss |

Smoke: `/crm/leads/` 200, schedule 302, response 302, `/crm/follow-ups/` 200, export 200.
