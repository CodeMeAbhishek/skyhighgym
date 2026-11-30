# Screen 21 — Print ID Card

| Field | Value |
|-------|-------|
| GymOWl path | `/members/profile/id-card?id=` → Generate → `/members/profile/id-card-print?id=` |
| SHG path | `/members/<pk>/membership/<membership_pk>/id-card/` (+ `/print/`) |
| Explored date | 2026-11-26 |
| Status | **Shipped** (agreed gaps closed; I05 deferred) |

Separate inventories: `21_print_id_card_GYMOWL_ONLY.md`, `21_print_id_card_SHG_ONLY.md`.

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Outcome |
|----|---------|--------|-----|----------|---------|
| I01 | Entry from membership menu | Yes | Options → Print ID Card | **implement** | Closed |
| I02 | ID Card preview (front + reverse) | Yes | Standalone preview | **implement** | Closed |
| I03 | Generate & Print | Yes | `/id-card/print/` + `window.print` | **implement** | Closed |
| I04 | Photo / gym logo / brand | Yes | Photo + brand | **implement** | Closed |
| I05 | Blood group / batch fields | Shown | No model fields | **defer** | Still — / programme label |
| I06 | Membership-scoped valid till / fees | Yes | Period + linked payment | **implement** | Closed |

## Post-implement verification

Re-opened GymOWl `id-card?id=842372` (Generate CTA + dual card faces) and SHG `/members/32/` → Options → Print ID Card → preview + print URL.

| Gap | Result |
|-----|--------|
| I01 | Closed — Options first item, `target=_blank` |
| I02 | Closed — front/reverse with brand, fields, jurisdiction |
| I03 | Closed — Generate navigates to print; auto print dialog |
| I04 | Closed — logo + signature from brand; photo when present |
| I05 | Deferred — Blood Group `—`; Batch = programme label |
| I06 | Closed — Valid Till / Duration / Fees / Receipt from period + payment |
