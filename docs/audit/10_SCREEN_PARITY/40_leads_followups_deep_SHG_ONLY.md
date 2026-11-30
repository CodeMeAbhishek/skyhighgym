# Screen 40 — Leads (Enquiry) + Follow Up deep inventory (SHG ONLY)

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Paths | `/crm/leads/`, `/crm/leads/add/`, `/crm/follow-ups/`, `/crm/inquiry/`, lead detail/edit/delete/convert |
| Explored | 2026-11-28 (code + live `127.0.0.1:8000`) |
| Side | **SHG only** |

## A. Navigation

- Sidebar Main: Dashboard → **Enquiry** → **Follow Up** → Members…
- Enquiry list CTAs: **Quick Inquiry**, **Add Enquiry** (gated by Lead `add`)
- Settings: Enquiry analytics / CRM settings (not on list page)

## B. Enquiry list (`/crm/leads/`)

### Pipeline KPIs (live sample)

Open 1 · Closed 6 · Not Interested / Call Done / Call Not Connected · Enquiry Ratio %

### Filters

Search · Handled by · Source · Trial booked · Gender · Status · From/To · Priority · Interest (Hot/Warm/Cold) · Per page · Apply / Clear · **Export**

### Columns

Enquiry No. · Enquiry Date · Name & Mob. · Trial Booked · Trial Confirmation · Handle by · Enquiry type (score + source) · Remark/Summary · Status · Actions

### Row actions (open / non-converted)

- **Sale Enquiry** → `/crm/leads/<id>/convert/`
- **Enquiry Resale** → `/crm/leads/<id>/resale/`
- **Edit Enquiry** → full-page edit
- **Schedule Follow Up** → lead detail `#follow-ups` (not list modal)
- **More**: View Details + named statuses (Not Interested / Call Done / Call Not Connected) + full status list

Converted rows: View Member + Resale only.

### Add / edit / delete

| Action | Surface | Notes |
|---|---|---|
| Add | Full page `/crm/leads/add/` + Quick Inquiry `/crm/inquiry/` | Dense GymOWl-parity fields on lead form (see screen 15) |
| Edit | Full page `/crm/leads/<id>/edit/` | Same form |
| Delete | `/crm/leads/<id>/delete/` confirm | `LeadPermissionMixin` `delete`; **not** on list row menu |
| Status stamps | POST `set-status` | From row dropdown |
| Export | `/crm/export/` | Excel; needs Lead `export`; **only honors `search` GET** (not full list filters) |

### Models / URLs

- `Lead`, `LeadStatus`, `LeadSource`, `LeadFollowUp`, interactions/tasks/notes
- URLs in [`crm/urls.py`](../../../crm/urls.py)

## C. Follow Up queue (`/crm/follow-ups/`)

### Layout

- **My queue** / All toggle (`mine=1`)
- Sections: **Overdue** · **Due today** · **Upcoming** (not one flat paginated table)
- Columns: When · Enquiry · Source · Status · Interest · Assignee · Notes · Actions
- Actions: **Mark done** (POST complete) · View lead
- **No** Edit Response / History / Convertibility edit on queue
- **No** Follow Type / Status / Allocate filters matching GymOWl FU list
- Create path: from lead detail / add_follow_up — not a top-level Add on queue

### `LeadFollowUp` fields

scheduled_date · follow_up_type (CALL/VISIT/…) · convertibility (HOT/WARM/COLD) · allocate_to · notes · completed*

Automation ([`crm/services/automation.py`](../../../crm/services/automation.py)): auto-assign least-loaded; **default first follow-up** on new lead — **not** birthday / expiry / renewal task generation into this queue.

### Dashboard hybrid (related, not this URL)

[`members/views.py`](../../../members/views.py) `_dashboard_follow_up_rows`: CRM follow-ups **plus** membership-renewal due rows on **Dashboard** only — closer to GymOWl’s mixed queue, but separate from `/crm/follow-ups/`.

Member list “Schedule Followup (CRM)” deep-links to inquiry intake with phone prefill — not a true member follow-up entity.

## D. Permissions (SHG Access Levels)

[`crm/permissions.py`](../../../crm/permissions.py) → `has_model_permission(user, 'Lead', action)`.

Default role matrix ([`members/enhanced_permissions.py`](../../../members/enhanced_permissions.py)):

| Role | Lead |
|---|---|
| Admin | view, add, change, delete, export, manage |
| Staff | view, add, change, export (no delete/manage) |
| Viewer | view only |

**Not** verb-grained like GymOWl (no separate Sale Enquiry / Schedule Follow up / Followup Done / Send SMS checkboxes). Follow-up complete uses Lead `change`.

## E. Gaps vs long-time GymOWl desk habits (facts only; no verdict here)

- Add is full-page (plus Quick Inquiry), not modal-on-list
- Schedule Follow Up leaves list → detail anchor
- FU queue is lead-scoped sections; member Birthday/Expired automations live mainly on Dashboard (partial), not `/crm/follow-ups/`
- No Response + History modal on Done
- Delete exists but off list; SMS / bulk assign absent (`LeadInteraction` type `SMS` is log-only)
- Permissions coarser than GymOWl Access Control ENQUIRIES/FOLLOWUPS verbs
- Export filter parity weaker than list UI

## F. Agent code cross-check

[SHG Lead/Follow-up inventory](d7cc06fa-081e-40cb-9989-b2cf8e2032f1) matches this note; use it for URL/line citations.
