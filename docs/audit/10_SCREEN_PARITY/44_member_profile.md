# Screen 44 — Member Profile shell (parity)

| Field | Value |
|---|---|
| GymOWl | `/members/profile/memberships?id=` — see `44_member_profile_GYMOWL_ONLY.md` |
| SHG | `/members/<pk>/` — see `44_member_profile_SHG_ONLY.md` |
| Date | 2026-12-02 |
| Status | Implementing shell layout |

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Status |
|---|---|---|---|---|---|
| MP01 | Left member rail (avatar, name, Client ID) | Yes | No | Restructure | agreed |
| MP02 | Rail CTA Add to New Sale | Yes | Button Renew only | Map to Renew / sale | agreed |
| MP03 | Rail nav: Edit, Memberships, Follow Ups, Payment History, Report Card, Workout, Diet, Documents, Attendance, Biometric, Health, Notes | Yes | Scattered buttons / sections | Rail + anchors/links | agreed |
| MP04 | Personal info 3-col grid (mobile, email, DOB, anniversary, emergency name/no) | Yes | Inline paragraphs | Restructure | agreed |
| MP05 | Membership tablist Active/Past/Upcoming/Transferred/Freeze/Referral PT/Group Members | Yes | All/Transferred only | Expand tabs | agreed |
| MP06 | Active table GymOWl columns + row kebab | Yes | Different summary table | Align Active tab table | agreed |
| MP07 | Upload Documents | Yes | Missing | Deferred if no model | deferred |
| MP08 | Group Members / Referral PT panels | Yes | Partial elsewhere | Stub or wire existing | partial |

## Agreed implement (this pass)

Restructure `member_detail.html` into GymOWl shell:

1. Left rail + main pane
2. Personal info grid
3. Membership tabs with Active table columns matching GymOWl; reuse existing period data
4. Rail links → existing SHG URLs/anchors where available; label-only/disabled where missing

## Post-implement verification

| ID | Check | Result |
|---|---|---|
| MP01 | Left rail (avatar, name, Client ID, Add to New Sale) | **closed** — `_member_profile_rail.html` |
| MP03 | Rail nav links / anchors | **closed** — CRM Follow Ups, muted Upload/Notes where needed |
| MP04 | Personal info 3-col grid in main pane | **closed** — mobile, email, DOB, anniversary, emergency |
| MP05 | Tablist Active/Past/Upcoming/Transferred/Freeze/Referral PT/Group | **closed** — 7 tabs |
| MP06 | GymOWl column table + row kebab | **closed** — kebab preserves edit/freeze/upgrade/addon/renew/invoice/delete/WhatsApp |
| MP07 | Upload Documents | **deferred** — rail muted “Coming soon” |
| MP08 | Referral PT / Group Members | **partial** — empty-state stubs |

### Visual re-verify (2026-12-02 CDP screenshots)

GymOWl vs SHG gaps closed in this pass:
- Single main pane (Memberships / Payment / Attendance swap via rail — not stacked)
- Personal info bordered box; blank empties (no em dashes clutter)
- Accent underline tabs + pane title underline
- Rail accent active tint; Client ID line only (no Reg second line / Delete on rail)
- Active Status blank like GymOWl; Sessions as `N/N`
- Payment/Attendance headers flattened to white card (no green/blue gradient bars)

### Re-verify pass 2 (2026-12-02, REA CDP screenshots side by side)

Closed:
- Rail identity is now a horizontal tinted card (avatar left, name + `Client ID : …` right), not a centered stack
- Rail is flat with a right divider instead of a bordered card; CTA is auto-width; active item uses accent text + icon
- Personal info is a bordered 3×2 cell grid (#f4f4f4, dividers, bold dark labels, smaller values)
- Tabs have a 4px accent underline; inactive tabs light grey; active tab not bold
- Every tab panel is a bordered card with a bold title row (`membership-owl-panel`); table header is white (overrides the global navy `thead`)
- Tests: `members/tests/test_member_profile_shell.py`

Still different by product shell: SHG keeps app icon sidebar + member rail; GymOWl collapses app nav to hamburger.
