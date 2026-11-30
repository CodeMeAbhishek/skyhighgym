# SHG full UI/UX scan note (REA + static)

SHG-only. No GymOWl comparison.

## Coverage

### Hubs / lists opened via REA (CDP logged-in Chrome)

| Route | Notes |
|-------|--------|
| `/dashboard/` | Overview KPIs contrast fixed |
| `/crm/leads/` | Filters labeled; light headers fixed |
| `/crm/follow-ups/` | KPI labels + empty states |
| `/crm/` | CRM dashboard — purple/gold KPIs fixed |
| `/crm/analytics/` | Purple theme removed |
| `/members/` | Shared list surfaces |
| `/members/renewal/` | Ending-within + Renew |
| `/members/incomplete/` | Dues empty |
| `/members/packages/` | `table-light` thead; 0 unnamed |
| `/members/membership-analytics/` | thead grey-on-dark fixed |
| `/members/attendance/` | Visited in batch |
| `/members/payments/` | Visited in batch |
| `/members/roles/`, `/user-roles/`, `/audit/activities/` | Visited by parallel scan |
| `/classes/` | Visited in batch |
| `/members/coupons/` | Visited in batch |

### Route inventory (sidebar) — paths exist

All major sidebar destinations resolve under `/dashboard/`, `/crm/*`, `/members/*`, `/classes/*`, `/accounts/profile/` (anonymous curl redirects to login; authenticated CDP used for UI).

### Forms / detail (partial)

- Enquiry add `/crm/leads/add/`, inquiry `/crm/inquiry/`, trials `/crm/trials/` — in inventory; open in follow-up if needed
- Member detail / renew form — static contrast fixes applied on renew badges
- Package/coupon/expense/staff add forms — same shell + surfaces CSS

## Issues closed this pass

| Severity | Issue | Fix |
|----------|--------|-----|
| High | Light card-header + light text (dimmed titles) | Global + `.lead-card` dark ink |
| High | Grey thead text on dark thead (members list / analytics) | Guards + `.ma-table` light text |
| High | White on gold KPI (dashboard / CRM) | Dark ink on orange; SHG tokens |
| Medium | Purple CRM / dashboard tiles | Replaced with `--primary-*` / accents |
| Medium | Enquiry unlabeled filter selects | Visible labels |
| Medium | Renewal upcoming badges white-on-gold | Dark text on orange |

## Regression guards (do not weaken)

In [`static/shg_surfaces.css`](../../static/shg_surfaces.css) + [`docs/ux/SHG_SURFACES.md`](SHG_SURFACES.md):

1. Never grey body color on dark thead
2. Light card headers must use `#212529`
3. No purple page themes
4. No white text on pale gold/yellow
5. Prefer CSS variables over one-off hex
6. `thead.table-light` keeps dark text on light bg

## Follow-up from full REA pass (42/42 routes)

Closed after [Full REA UX scan](ff4c9cf4-37d2-41fd-9318-d91a887fc3bd):

- Unmapped punches: labeled row `select`/`input` (was ~100 unnamed comboboxes)
- Sidebar `.nav-link.active`: dark ink + accent inset (was blue-on-blue ~1:1)
- Dashboard / member-detail colored `.card-header`: darkened fills + white titles
- Badges `bg-success|danger|info|primary`: darker fills for white text
- Workout / diet hub `h1`: explicit light text on dark hero

## Attendance IA (redundancy)

`/members/attendance/` had overlapping “unmapped” counts (day vs backlog), a full punch table above the roster, and Phone/PIN duplication. Simplified: one backlog CTA, punch log collapsed under `<details>`, roster is primary, column renamed to Phone.

## Remaining (low / deferred)

- Data-driven CRM status badge colors may still fail contrast if a status color is very light
- Dense table icon buttons &lt; 44px touch targets
- Deep form wizards (member registration) — not every step REA-walked this pass

## Re-verify

Hard-refresh (Ctrl+F5). Spot-check: Enquiry, Dashboard overview KPIs, Membership Analytics table header, Packages (`table-light`), CRM dashboard stats.
