# Screen 01 — Dashboard (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/dashboard` |
| SHG path | `/dashboard/` |
| Explored date | 2026-11-24 |
| Status | **Implemented** — GymOWl feature/function parity on SHG (Bootstrap styling) |

**Side inventories (do not mix):**

- GymOWl only: [`01_dashboard_GYMOWL_ONLY.md`](01_dashboard_GYMOWL_ONLY.md)
- SHG only: [`01_dashboard_SHG_ONLY.md`](01_dashboard_SHG_ONLY.md)

---

## Feature matrix (post-implement)

| ID | Feature | GymOWl | SHG | Decision |
|---|---|---|---|---|
| D01 | Refresh control | Yes | Yes | match |
| D02 | Date range scoping | Yes | Yes (`from`/`to` + Apply) | match |
| D03 | Search & Create New Sales | Yes | Yes (live typeahead → profile; Search → list; New Sale) | match |
| D04 | Follow-ups table on dashboard | Yes | Yes (CRM + membership renewal) | match |
| D05 | Follow-up row Done / Response | Yes | Yes (CRM Done + renewal Done) | match |
| D06 | Members Active / Upcoming KPIs | Yes | Yes | match |
| D07 | Follow Ups Total / Done KPIs | Yes | Yes | match |
| D08 | Enquiry New / Sales KPIs | Yes | Yes | match |
| D09 | Attendance present / Absent | Yes | Yes | match |
| D10 | Birthday / Anniversary | Yes | Birthday yes; Anniversary **0** (no field) | partial |
| D11 | Sales KPI grid | Yes | Yes (fresh/renewal/balance/PT/transform/upgrade/transfer) | match |
| D12 | Live Members | Yes | Approx (punches last 3h) | match (approx) |
| D13 | Charts Lead Types / Members trend | Yes | Yes | match |
| D14 | Biometric punch feed + unmapped | No | Yes | **keep** — SHG advantage |
| D15 | Totals / renewals / analytics / backup | Different | Yes | **keep** — SHG native |

---

## Post-implement verification (2026-11-24)

| Step | Result |
|---|---|
| GymOWl-only inventory | Done |
| SHG dashboard rebuilt to GymOWl layout | Done |
| Side-by-side re-verify | Done — Refresh, Search & Create, date range, Follow Ups (Hide/type/rows/Done/Response), Overview KPI set, Live, Lead Types, Members trend all present on SHG |
| Known gaps | Anniversary field missing (shows 0); Upgrade untracked (0); Live ≈ last-3h punches |
| Ready for Screen 02? | **Yes** — when you say go |

## UI test pass (2026-11-24)

| # | Action | Result |
|---|---|---|
| 1 | Land `/dashboard/` | PASS — header, date range, Follow Ups, Overview, charts, biometric |
| 2 | Hide / Show Follow Ups | PASS — table hides; Show restores |
| 3 | Follow-up type = Membership Renewal | PASS — renewal row shown |
| 4 | Follow-up type = CRM Follow Up | PASS — count 0 when none open |
| 5 | Row menu Response / Done | PASS — Done dismisses renewal row (session) |
| 6 | Date range Nov 1–24 Apply | PASS — Total Sales 2 / ₹19500 (today-only was 0) |
| 7 | Members KPI click | PASS → `/members/active/` |
| 8 | Search & Create → Sapna | PASS → member list 1 result |
| 9 | New Sale | PASS → `/members/add/` wizard |
| 10 | Lead Types + Members trend chart | PASS — Walk-in 1; Active 27 / Inactive 3 chart |
| 11 | Sales grid cards present | PASS — Fresh/Transform/PT/Upgrade/Transfer/Live |

**UI fixes during test:** removed card hover `transform` (broke KPI clicks); absolute Hide/Show URLs; follow-up dropdown `z-index` / overflow so Done is clickable.

## REA compare (2026-11-24)

CDP `http://127.0.0.1:9222` → `user-rea` `list_browser_targets` + `inspect_web_page` (passive).

| Evidence | App | Artifact |
|---|---|---|
| EV-REA-019 | GymOWl | [`../07_EVIDENCE/EV-REA-019-GYMOWL-DASHBOARD.json`](../07_EVIDENCE/EV-REA-019-GYMOWL-DASHBOARD.json) |
| EV-REA-020 | SHG | [`../07_EVIDENCE/EV-REA-020-SHG-DASHBOARD.json`](../07_EVIDENCE/EV-REA-020-SHG-DASHBOARD.json) |
| Summary | Both | [`../07_EVIDENCE/EV-REA-019-DASHBOARD-COMPARE-SUMMARY.json`](../07_EVIDENCE/EV-REA-019-DASHBOARD-COMPARE-SUMMARY.json) |

### Feature labels (a11y presence)

All GymOWl dashboard feature strings observed on SHG: Refresh, Search & Create, New Sale, Follow Ups, Hide, Done, Members / Follow Ups / Enquiry / Attendance / Events, Total/Fresh/Renewal/Balance/Transformation/PT/Upgrade/Transfer sales, Live Members, Lead Types, Members Counting by Trend.

### Structural deltas (not feature gaps)

| Topic | GymOWl (REA) | SHG (REA) |
|---|---|---|
| Stack | SPA bundles (`Dashboard-*.js`, `FollowupDone`, `FollowupResponseHistory`, `NewSaleModal`, `LeadTypeChart`, `MemberCountingChart`) | Django SSR; few static resources |
| KPI a11y | Separate headings per card | Combined card link names |
| Row menu name | `more_vert` | Ellipsis button (no Material icon name) |
| Search & Create | Ties to `NewSaleModal` asset | Live typeahead (`/members/search/live/`) → profile; Search → member list; New Sale wizard |
| SHG-only blocks | — | Biometric feed, analytics tables, email backup |

**Verdict:** REA confirms **feature/function label parity** on Screen 01. Remaining gaps are data fields (anniversary/upgrade) and implementation style (SPA modal vs SSR links), not missing dashboard widgets.
