# Back navigation audit (ui-ux-pro-max + REA)

Date: 2026-11-25  
Scope: SHG staff shell pages (sidebar + main). Evidence: template inventory, authenticated fetch of hub routes, REA `inspect_web_page` on dashboard, Cursor CDP on live feed / forms / member detail.  
REA `capture_browser_scenario` against Comet CDP was blocked (`target_unavailable` / Playwright cleanup); page inspect + same-origin fetch used instead.

## Pro Max rules that apply

| Rule | Severity | Guidance |
|------|----------|----------|
| **Back Button** (browser/app) | High | Preserve history; don’t break browser Back (`pushState` OK; avoid `location.replace()` traps). |
| **Breadcrumbs** | Low | Use for **3+ levels** of hierarchy. Don’t force on flat single-level hubs. |
| **Active State** | Medium | Current section must be visually indicated (sidebar active link). |
| **Skip Links** | Medium | Skip to main content on nav-heavy apps. |
| **Deep Linking** | Medium | URLs should reflect view/state (query params OK). |

**SHG mapping:** Staff UI is a persistent sidebar ops shell. Sidebar + active state = primary wayfinding. In-page **“Back to …”** is for **drill-downs / forms** (leave a child surface to a known parent), not for re-stating sidebar links.

## Verdict summary

| Pattern | Recommended? | Notes |
|---------|--------------|-------|
| Browser Back works (no `history`/`location.replace` traps found) | **Yes — required** | Pass |
| Sitewide breadcrumbs on every list | **No** | Flat hubs + sidebar; Pro Max says breadcrumbs for 3+ depth only |
| “Back to list/parent” on detail & forms | **Yes** | Coupons, expenses, member detail, plans, CRM lead forms |
| “Back / Attendance” on top-level Attendance/Unmapped lists when sidebar already shows the parent | **No** | Redundant with Attendance group |
| Empty-state exit (“Attendance hub”) when feed has no rows | **Yes (conditional)** | Empty CTA, not permanent chrome |
| Skip to main content | **Yes** | Present in shell |

## Hub / list pages (REA + fetch)

No in-page Back chrome on these (correct for sidebar shell):

| Route | Title | In-page Back | Verdict |
|-------|-------|--------------|---------|
| `/members/attendance/` | Attendance | No | OK — hub |
| `/members/attendance/live/` | Live punch feed | No (empty-state hub link only) | OK |
| `/members/attendance/leaders/` | Leaders | No | OK |
| `/members/` | Members | No | OK |
| `/members/packages/` | Packages | No | OK |
| `/members/coupons/` | Coupons | No | OK |
| `/members/expenses/` | Expenses | No | OK |
| `/members/reports/attendance/` | Attendance Report | No | OK |
| `/members/staff/` | Staff | No | OK |
| `/members/devices/` | Biometric Devices | No | OK |
| `/members/membership-analytics/` | Membership Analytics | No | OK |
| `/members/diet-plans/` | DietPlan | No | OK |
| `/members/workout-cards/` | Workout Card | No | OK |
| `/members/memberships/` | Memberships | No | OK |
| `/classes/` | Group Classes | No | OK |
| `/dashboard/` | Admin Dashboard | No | OK (REA inspected) |

### Mild redundancy to clean

| Route | Control | Recommendation |
|-------|---------|----------------|
| `/members/punches/unmapped/` | Header **Attendance** → Overview | **Remove** — sidebar already has Overview / Attendance |
| Live empty state | “Attendance hub” | Keep only when empty |

## Drill-down / form pages (recommended Back)

| Surface | Back target | Verdict |
|---------|-------------|---------|
| Coupon add/edit | Back to coupons | Recommended |
| Expense add/edit | Back to expenses | Recommended |
| Member detail | Top **← Members** (`shg-back-link`), not action-row button | Recommended (GymOWl-aligned) |
| Member plans / report cards | Back to member | Recommended |
| Class detail | Back → class list | Recommended |
| CRM lead form / intake / convert | Back to Leads / Enquiry / Lead | Recommended |
| Invoice | ← Back to Member | Recommended |
| Membership edit / transfer / convert / delete confirms | Arrow back to member context | Recommended |
| Audit / activity / excel OTP flows | Back to Dashboard | Recommended (wizard/utility) |
| Auth (OTP, forgot, setup) | Back to login/profile | Recommended (no sidebar) |

## Depth-3+ (breadcrumb optional)

Only worth breadcrumbs if we keep stacking: e.g. **Members → Member → Membership edit → Transfer**. Today those screens already use a single parent “Back to member/list”. Full breadcrumb trail is **optional**, not required by Pro Max.

## Anti-patterns to avoid

1. Adding “Back” on every hub that already has sidebar siblings.  
2. Breaking browser Back with `location.replace()` after POST without a clear redirect.  
3. Sitewide breadcrumbs that duplicate the expanded sidebar.  
4. Labeling body metrics “Back” (report card `back_cm` is body measurement — not nav).

## Follow-ups (agreed cleanup)

1. Drop Unmapped header **Attendance** button (sidebar owns parent).  
2. Keep form/detail “Back to …” links.  
3. Do **not** add global breadcrumbs unless a multi-step wizard needs them.  
4. Leave browser history alone (already OK).
