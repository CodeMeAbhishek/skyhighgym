# SHG surface rules (ui-ux-pro-max mapped)

Sky High Gym staff UI. Keep polish inside the existing Bootstrap shell. Do **not** adopt Pro Max purple / cream / terracotta palette suggestions.

### Theme (Light / Dark)
- Profile menu Theme radios set `data-theme` + Bootstrap `data-bs-theme` on `<html>`; persist `localStorage.shg-theme`
- FOUC boot script in `base.html` head; styles in `static/shg_theme.css`; toggle in `static/shg_theme.js`
- Unset preference defaults to **light** in both boot + JS (no OS `prefers-color-scheme` — avoids dark flash on refresh)
- Dark keeps SHG **slate** brand (not OLED purple/glow). Body/card/sidebar/form/table text must stay ≥ ~4.5:1
- Dark muted/secondary copy uses `--muted-text` (~`#c5d0dc`), not Bootstrap `#6c757d` (fails on charcoal)
- Page `<style>` blocks must use `var(--muted-text|--text-dark|--bg-light|--bg-hover|--border-color)` — hard hex greys/whites win over `shg_theme.css` and break dark mode (CRM `h1`, lead-card headers, attendance hubs)
- Light card headers in dark → elevated dark surface + light ink (never white text on `#f8f9fa`)
- Contextual table rows (`.table-warning` etc.) use dark amber/tinted fills in dark theme — never Bootstrap pale yellow + light ink
- Outline action buttons set Bootstrap 5.3 `--bs-btn-*` vars in dark so View/Edit/WA glyphs stay visible
- Respect `prefers-reduced-motion` (notification slide-off; shell transitions)

## Tokens (source of truth: `templates/base.html`)

| Role | Variable | Hex |
|------|----------|-----|
| Chrome / primary | `--primary-dark` | `#2c3e50` |
| Secondary chrome | `--primary-light` | `#34495e` |
| Info / primary CTA accent | `--accent-blue` | `#3498db` |
| Success | `--accent-green` | `#27ae60` |
| Warning / renewal | `--accent-orange` | `#f39c12` |
| Danger | `--accent-red` | `#e74c3c` |
| Page background | `--bg-light` | `#f8f9fa` |
| Surface | `--bg-lighter` | `#ffffff` |
| Body text | `--text-dark` | `#2c3e50` |
| Text on dark | `--text-light` | `#ecf0f1` |

Pattern: **data-dense + drill-down** ops dashboard (tables, filters, KPIs). CTA for primary work above the fold.

### Header device status
- Profile menu rows from active `Device`: **Device Online** (punch / ADMS activity within 15m) · quieter labels when `last_seen_at` is stale
- Role letter from `Device.device_type` (P/S/T/Q); blank falls back to list order
- Live path: eSSL → Cloudflare ADMS → `/iclock/` (no Fly puller)

### Attendance hierarchy
- `/members/attendance/` — **Hub** (path cards → Live / Leaders; today KPIs)
- `/members/attendance/live/` — **Live punch feed** (newest first, live pulse)
- `/members/attendance/leaders/` — **Leaders** (rank by Most streak or Most present)
- Sidebar: expandable **Attendance** group owns navigation (Overview / Live punch feed / Leaders / Need follow-up / Unlinked check-ins); do not also list Unmapped under Setting
- `/members/attendance/follow-up/` — **Need follow-up** list (Config `attendance_followup_days`; Overview KPI links here). The automatic 9 AM reminder ignores Allow SMS. The row SMS button needs Allow SMS and Access Control `AttendanceRecord.send_sms`; already-sent asks before resend
- `/members/reports/messages/` — **SMS Report**. `/members/reports/emails/` — **Email Report** (same view gate). CSV/Excel stay owner + OTP. Hidden members stay off both reports until unhide
- No in-page segment strip or path cards that repeat those links
- SHG tokens only (no OLED / purple skins)

### Membership freeze
- `/members/membership-settings/` — Setting → Membership Settings (allow / min–max days / frequency / fee)
- Member detail → Freeze / Unfreeze drill-downs (`membership_freeze_form`, `membership_unfreeze_confirm`)
- `/members/<pk>/biometric/` — Add Biometric (PIN mapping) + Block/Unblock from Essl (software + dry-run log; Take FingerPrint deferred)
- Use `shg-page-header`, `js-busy-on-submit`, `required-asterisk`, Back to member on forms only
- Frozen badge = `bg-info text-dark`; hide Freeze when policy off or membership expired/transferred
- Entry rule: frozen **or** `is_device_blocked` → not active for entry
- Nightly: `python manage.py process_membership_freezes`
- Live Essl push only if `DEVICE_COMMANDS_LIVE=True` (default off)
- GymOWl **Block from Essl** is a separate biometric device deny — optional checkbox on freeze form

### Membership upgrade
- Member detail → membership row **Upgrade** → `/members/<pk>/membership/<id>/upgrade/`
- Credit = prorated remaining paid on the period (excludes FREEZE / negative rows)
- Due ≈ package − credit − discount + surcharge; payment type `UPGRADE` feeds dashboard Upgrade count
- Keep original start date; recompute end from new package duration (+ add-on days + upgrade grace)
- Category tabs via `_package_category_picker.html`; package `upgrade_grace_days` + form override
- Firm/GSTIN on sale forms via `_sale_member_profile`
- Invoice face (shared `_invoice_document.html` + `shg_invoice.css`): Bill from/to, GST NO / SAC / Place of Supply, CGST·SGST; GymOWl-style **Discount** footer = (list−charged)+(tax%×list) without reducing Paid; bill no from monotonic FY `InvoiceSeries` (`PREFIX/YYYY-YY/N`, never reused on delete)
- **Tax & Invoice** settings: Setting → `/members/tax-invoice-settings/` (`GymTaxSettings` singleton). Manages gym GSTIN / SAC / place of supply; `.env` seeds first load; blank GSTIN hides GST NO on bills
- **Gym Details** settings: Setting → `/members/gym-details/` (`GymProfileSettings` singleton). Name / short name / branch / address / contact / logo / tagline; `.env` seeds first load; `brand_context()` prefers DB. GSTIN shown read-only with link to Tax & Invoice
- Activate/Deactivate lists (packages, group classes, coupons): deactivated rows stay visible with **Activate**; optional **Active only** filter — do not hide the row on deactivate
- Staff list is different (2026-12-10): ⋮ **Activate login / Deactivate login** only switches sign-in (Login on / Login off badge, **Login on only** filter); the staff row itself stays active
- Payment sub-logs: `PaymentAuditLog` survives payment delete (`SET_NULL` + `payment_ref`); invoice view writes Activity + Audit VIEW

### Membership convert (GP ↔ PP)
- Member detail row **Convert to PP/GP** → `/members/<pk>/membership/<id>/convert/`
- Title **Convert Plan**; confirm flips program type + retags linked payments
- GymOWl has no Convert action — SHG-owned

### Membership transfer
- Member detail row **Transfer** → `/members/<pk>/membership/<id>/transfer/`
- Title **Transfer Plan**; prefill destination start/end from source period
- Single **Transfer To** control (filter + select); no separate Search members field
- Blocks target only when an **active** same-type period overlaps dates (current or upcoming). Already-transferred shells ignored. Source may be left with no future membership after transfer — allowed
- Moves period + linked payments; source status Expired — Transferred
- Optional **Transfer fee** block: amount, payment method, Apply taxes, generate invoice + comment; fee `PaymentHistory` type `TRANSFER` on destination period; invoice redirect when checked
- Add New Member modal still deferred (create member first, then transfer)

### Membership resale
- Member detail chrome + row **Resale** → `/members/<pk>/resale/` (same form shell as Renew)
- Title **Resale Plan**; submit creates new period + `PaymentHistory` type `RESALE`
- Permission: same as Renew (`Member.renew`); overlap rules same as renew
- Renew / Resale / Upgrade share **Member / billing details** (`_sale_member_profile.html`): phone, email, GST/firm, vax/Aadhaar, blood group
- Enquiry → Resale: CRM lead **Resale** → `/crm/leads/<id>/resale/` (phone match or converted member)
- Due renewal list: **Without Resale Payment** filter
- Member `blood_group` on add/edit + ID card

### Membership add-on days
- Member detail row **Add-On Days** → `/members/<pk>/membership/<id>/addon-days/`
- Extends `end_date` by days or months; increments `add_on_days`; optional remark in notes
- No payment/invoice; remove resets tracked add-on days when counter > 0
- History table shows Add-on column; staff attribution deferred (audit log)

### Print ID Card
- Member detail row **Options → Print ID Card** → `/members/<pk>/membership/<id>/id-card/` (new tab)
- Preview: front + reverse; **Generate & Print ID Card** → `/…/id-card/print/` (auto `window.print`)
- Fields from member + period + linked payment; blood group / true batch deferred (show —)
- Standalone print shell (not `base.html`); SHG brand tokens via `gym` context
- Fixed card size **95×60 mm** on screen and print (no fluid stretch)

### Member detail back nav
- Top **← Members** (`shg-back-link`) above the profile card — not in the action button row
- Action row stays Edit / Biometric / Delete / Renew / plans only

## Shared classes (`static/shg_surfaces.css`)

- `shg-page-header` — title + one subtitle + action cluster
- `member-detail-actions` — flex-wrap + gap so wrapped buttons (e.g. Report cards under Edit) keep spacing
- `shg-segment-strip` — All / Active / Renewal / … segment buttons (canonical escape to full list = **All**; do not also put **All members** in the page header)
- `shg-filter-toolbar` — search-first; More filters collapsed by default. Auto-open only for plan/series/program/gender/without_resale or non-default sort. Birthday = segment strip only (no More-filters toggle). Sidebar **All members** active only on `/members/` (not Renewal/Active/…)
- `shg-empty` / `shg-empty--filtered` — empty & no-result copy with next action
- `shg-table-wrap` — row hover only; **never** override thead text color; contain overflow-x
- `shg-row-actions` / `shg-actions-cell` — full-label action buttons wrap inside the cell (laptop root fix; do not drop labels)
- `shg-row-actions--primary` + `shg-actions-menu` — keep 2–3 primary row actions visible; park secondary/destructive under Bootstrap **Options** dropdown (progressive disclosure; SHG tokens, not dark/purple skins)
- Focus: global `:focus-visible` ring using `--accent-blue`
- Clickable: `a`, `button`, `[role=button]`, `.btn` get `cursor: pointer`
- Motion: honor `prefers-reduced-motion`
- Regression guards in the same file for thead + light card headers + warning text
- Laptop shell (`base.html`): narrower sidebar + denser padding at ≤1600 / ≤1400 / ≤1200 — reclaim width without hiding data

### Button icons (app-wide)

- Staff `.btn` labels use Font Awesome (`fas` / `fab`) + visible text — no emoji-as-icon
- Decorative icons: `aria-hidden="true"`; icon-only controls need `aria-label` / `title`
- Shared alignment: `.btn` is `inline-flex` with `gap` so icons sit flush with labels
- Common map: Save=`fa-save`, Cancel/Close=`fa-times`, Back=`fa-arrow-left`, Edit=`fa-edit`, Delete=`fa-trash-alt`, Search=`fa-search`, Renew=`fa-sync-alt`, New member=`fa-user-plus`, Open=`fa-folder-open`, Activate=`fa-check-circle`, Deactivate=`fa-ban`

## Hard rules — do not repeat these mistakes

1. **Never** set thead `color` to grey/body text. Dark thead (`--primary-dark`) keeps `--text-light`.
2. **Never** lighten `.card-header` background without also setting dark text (`#212529`) on the header and its headings.
3. **Never** introduce purple page themes (`#667eea`, `#764ba2`, `#6610f2`) or cream/terracotta skins.
4. **Never** put white text on pale gold/tan/yellow KPI cards; use SHG tokens or dark ink on warning orange.
5. **Never** rely on placeholder-only form controls — visible `<label>` or `aria-label`.
6. Prefer `var(--primary-dark|accent-*)` over one-off hex in page CSS.

## Back navigation (Pro Max)

- Rely on **browser Back** + **sidebar active state** for hubs/lists.
- Use in-page **Back to …** only on drill-downs/forms (detail → list, form → parent).
- Do **not** add sitewide breadcrumbs (flat ops shell; breadcrumbs only if 3+ deep wizards need them).
- Do **not** put “Back to Attendance/Overview” on pages already under the Attendance sidebar group.
- Full matrix: `docs/ux/BACK_NAV_AUDIT.md`.

## Interaction checklist (every staff list)

1. Search / primary filter visible without opening “More filters”
2. Labels on every control (or `aria-label`); never placeholder-only
3. Visible `:focus-visible` on keyboard nav
4. Empty: distinct empty vs filtered no-result with next action
5. Busy: `js-busy-on-submit` / loaders; sticky toasts for errors
6. Row hover highlight; primary row action obvious
7. No emoji-as-icon; Font Awesome / SVG only
8. **Pagination** for any table/list that can grow (Pro Max: don’t render unbounded tables; virtualize/paginate past ~50 rows). Use `{% include 'partials/pagination.html' with page_obj=page_obj %}` even when today’s data is small.

## Required field asterisks

- One marker only: CSS class `required-asterisk` (adds a single red `*` via `::after` in `base.html`).
- Do **not** also put `<span class="text-danger">*</span>` in the label, and do **not** reintroduce `:has(+ input:required)::after` global rules (those doubled with the class / JS).
- Global JS `markRequiredFieldAsterisks` adds the class for required inputs that lack a marker.

## Card headers (contrast rule)

- Default `.card-header` = dark bg + light text (`base.html`)
- Light headers (`bg-white` / `bg-light` / `.lead-card .card-header`) **must** set dark text. Never override only the background.

## Anti-patterns

- Purple-on-white or warm cream + terracotta themes
- Light card header background with inherited light text (dimmed titles)
- Pale gold/tan KPI cards with white text
- Dark mode by default
- Ornate chrome; unfiltered infinite tables with no search
- Blank empty screens or bare “0 results”
