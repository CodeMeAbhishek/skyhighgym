# SHG UX note — Renewal / dues family

SHG-only depth pass (REA + ui-ux-pro-max). No GymOWl comparison.

## Surfaces

| URL | Role |
|-----|------|
| `/members/renewal/` | Who is ending within N months |
| `/members/incomplete/` | Pending dues (Balance Due) |
| `/members/expired/` | Already ended |
| Dashboard Follow Ups | Renewal + CRM follow-up queue |

## Changes shipped

- Shared shell: `static/shg_surfaces.css`, focus-visible, skip link, progress bar IDs aligned with `shg_loaders.js`
- Rules: `docs/ux/SHG_SURFACES.md` (Bootstrap tokens; reject purple Pro Max palette)
- Renewal: “Ending within” months control in primary filter row; primary **Renew** row action; clearer empty copy with widen-to-6-months / Past Expired CTAs
- Dues: segment + empty “No pending dues” with clear next actions
- List: `shg-page-header`, `shg-segment-strip`, `shg-filter-toolbar`, `shg-table-wrap`, `aria-label` on icon actions
- Dashboard follow-ups: labeled filters; empty state points to renewal list

## REA (CDP `127.0.0.1:9222`)

| Page | Observed |
|------|----------|
| `/members/` | Landmarks: main, search “Filter members”, nav “Member segments”; 0 unnamed interactive |
| `/members/renewal/` | Heading “Members due for renewal”; combobox “Ending within”; Renew links named per member |
| `/members/incomplete/` | Heading + filtered empty “No pending dues”; 0 unnamed interactive |

### Post-implement verification

| Check | Result |
|-------|--------|
| Renewal primary “Ending within” labeled | Closed (a11y combobox name) |
| Row **Renew** actions named per member | Closed |
| Main / banner / search landmarks named | Closed (`Main content`, `App top bar`, `Filter members`) |
| Unnamed interactive controls | Closed (0 on renewal + dues + dashboard) |
| Dues empty / next actions | Closed |
| Dashboard follow-up type / per-page labels | Closed |
| Fourth Due Membership Report | Deferred — Renewal covers “ending soon” |

## Deferred

- Touch-target 44px on dense table icon buttons — optional later pass
- Next family hubs (Payments, Enquiry, Classes, Coupons) — Phase 3+
