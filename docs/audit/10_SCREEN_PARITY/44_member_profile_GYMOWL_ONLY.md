# Screen 44 — Member Profile shell (GymOWl ONLY)

| Field | Value |
|---|---|
| GymOWl path | `/members/profile/memberships?id={id}` (and sibling `/members/profile/*` tabs) |
| Explored date | 2026-12-02 |
| Method | REA `list_browser_targets` + `inspect_web_page` + a11y paging on Comet CDP `http://127.0.0.1:9222` |
| Evidence | `ev_0fafaf44805eb4e4b8bea027348510326346c3c957469af3bbf556b20f354df0` (Memberships - GymOWl, member Chirag Priyadarshi / id=846598) |
| Safety | Read-only; no save/delete/SMS/device commands |

## Page chrome (app shell)

- Top bar: menu, GYMOWL logo, notifications, gym + staff dropdown (`Skyhigh Gym…` / `AJAY PATHAK`).
- Title: **Memberships - GymOWl**.

## Left member rail (fixed profile chrome)

Observed in order:

1. Back link: **Member Profile** (`arrow_back_ios Member Profile`)
2. Avatar / placeholder image (`user`)
3. Member display name (e.g. Chirag Priyadarshi)
4. **Client ID :** label (value may be empty on this member)
5. Primary CTA button: **+ Add to New Sale**
6. Vertical nav list (Material icon + label), top → bottom:
   - Edit Profile
   - Memberships (active section when on this URL)
   - Follow Ups
   - Payment History
   - Report Card
   - Workout History
   - Diet History
   - Upload Documents
   - Attendance
   - Biometric
   - Health Assessment
   - Member Notes

## Main pane — Memberships view structure

### A. Page heading
- H1: **Memberships**

### B. Personal information strip (3-column grid)

| Label | Sample value (this member) |
|---|---|
| Mobile Number | 8866573658 |
| Email Address | chirag6752@gmail.com |
| DOB | 1993-03-25 |
| Anniversary Date | (empty) |
| Emergency Contact Name | (empty) |
| Emergency Contact No | 8758276724 |

### C. Membership status tablist (horizontal)

Selected on explore: **Active Membership**

Tabs (left → right):

1. Active Membership
2. Past Membership
3. Upcoming Membership
4. Transferred (`swap_horiz`)
5. Freeze (`ac_unit`)
6. Referral PT
7. Group Members (`groups`)

### D. Active Membership panel

- Subheading H2: **Active Membership**
- Data table (columns from UI screenshot + a11y table region):
  - Membership ID
  - Name
  - Duration
  - Sessions
  - Start Date
  - End Date
  - Add On Days
  - Add On Days Remark
  - Assigned Trainer
  - Status
  - Row kebab / more-actions control

Sample row (screenshot): ID `1419642`, Name `GYM WORKOUT`, Duration `1 Months`, Sessions `25/25`, Start `01 Dec, 2026`, End `31 Dec, 2026`, Add On Days `0`, Assigned Trainer `skyhigh gym`.

## Layout model (structure to mirror)

```
[ App top bar ]
┌──────────────┬────────────────────────────────────────────┐
│ Left rail    │ Main: Memberships                          │
│ avatar       │ ┌ personal info grid (3 cols) ┐            │
│ name         │ └─────────────────────────────┘            │
│ Client ID    │ [ Active | Past | Upcoming | … tabs ]      │
│ + New Sale   │ ┌ Active Membership table ─────────────┐   │
│ nav links…   │ └──────────────────────────────────────┘   │
└──────────────┴────────────────────────────────────────────┘
```

## Not clicked / not verified this pass

- Content of Past / Upcoming / Transferred / Freeze / Referral PT / Group Members panels
- Edit Profile / Follow Ups / Payment History / Report Card / Workout / Diet / Documents / Attendance / Biometric / Health / Notes destinations (paths only implied by nav labels)
- Row kebab menu actions on Active Membership
- Add to New Sale destination

## Stop

GymOWl member-profile **Memberships** shell inventory complete. Do not re-browse GymOWl until SHG-only inventory + gap note are written.
