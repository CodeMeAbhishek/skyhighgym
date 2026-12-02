# Screen 44 — Member Profile (SHG ONLY)

| Field | Value |
|---|---|
| SHG path | `/members/<pk>/` (`members:member_detail`) |
| Template | `members/templates/members/member_detail.html` |
| Explored date | 2026-12-02 |
| Method | Template/view inventory (local `127.0.0.1:8000` up; no GymOWl re-browse) |

## Layout model (current)

Single-column Bootstrap page under global SHG sidebar — **no dedicated left member rail**.

```
[ Global SHG sidebar + top bar ]
┌────────────────────────────────────────────────┐
│ Back to Members                                │
│ Card: photo + name + Reg No / Client ID        │
│ Inline contact / email / DOB / emergency / …   │
│ Membership Programs summary table (GP/PP)      │
│ Action button row (Edit, Renew, Biometric, …)  │
│ Upcoming Memberships                           │
│ Attendance (30 days)                           │
│ Payment History (paginated)                    │
│ Membership History tabs: All | Transferred     │
└────────────────────────────────────────────────┘
```

## Header / identity

- Photo (Cloudinary / placeholder)
- Name (H2)
- Reg No; optional Client ID; Door PIN badge
- Phone (+ copy), Email, Gender, DOB+age, Address
- Emergency name/number (combined line)
- Aadhaar, referral / referrals-made blocks
- Activity history modal button (staff)

## Membership surfaces

1. **Membership Programs** summary table: Program, Status, Duration, Start, End, Remaining Days, Actions (GP + PP rows)
2. **Upcoming Memberships** list/table
3. **Membership History** tabs: All | Transferred (with rich row actions: edit, convert, freeze, upgrade, addon, renew, WhatsApp, delete…)

## Other sections on same page

- Attendance last 30 days
- Payment History card + pagination + Staff column
- Freeze / active-status banners

## Navigation / actions (buttons, not left rail)

Present as buttons/links (subset): Edit Profile, Renew Membership, Biometric, Report cards (via URL `member_report_card_list`), Add Payment, Collect dues, WhatsApp, ID card, etc.

## Missing vs GymOWl shell labels (destination may exist elsewhere)

| GymOWl left-rail item | SHG on this screen |
|---|---|
| Left profile rail | **MISSING** |
| Add to New Sale (primary CTA in rail) | Renew exists as button; sale CTA not in rail |
| Follow Ups | Not in profile rail (CRM elsewhere) |
| Workout History | Hub elsewhere |
| Diet History | Hub / generate elsewhere |
| Upload Documents | **MISSING / not on detail** |
| Health Assessment | Body profile / report-card adjacent — not rail |
| Member Notes | Partial (notes flows elsewhere) |
| Membership tabs: Active / Past / Upcoming / Transferred / Freeze / Referral PT / Group Members | Only All + Transferred in history; programs table is separate |
| Active table cols: Membership ID, Name, Duration, Sessions, Start, End, Add On Days, Remark, Trainer, Status, kebab | Different columns (Program/Status/Remaining/Actions) |

## Stop

SHG inventory complete for profile shell comparison. Next: gap note only (no GymOWl re-browse).
