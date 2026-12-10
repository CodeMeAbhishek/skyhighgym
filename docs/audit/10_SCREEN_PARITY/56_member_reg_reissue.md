# Member registration reissue (series-only)

## SHG rules (implemented)

- Staff choose **target series** only; `allocate_reg_no` assigns the **next** number (no manual Reg No).
- **Renew / upgrade / resale:** Reg No **unchanged** unless **Issue new registration number** is checked.
- **Profile:** Default preset: Gym Owner on, desk off; owners may enable per role in Access Control (persists across deploy).
- **Door PIN:** `client_id` (10-digit mobile) is **never** changed on reissue.
- **Audit:** `MemberRegNoChangeLog` + `ActivityLog` / `AuditLog`.

## Data impact

All child tables use `Member.id` FKs only. Changing `reg_no` does **not** orphan payments, memberships, dues, attendance, SMS, or biometrics.

Caveats for gym staff:

- Re-printing an old invoice may show the **current** Reg No (not snapshotted on `PaymentHistory`).
- Search by an **old** Reg No will not find the member unless they use registration history on the profile.

## GymOWl parity

TBD: confirm whether GymOWl exposes an optional reissue checkbox on renew/upgrade and which roles may use it.

## Post-implement verification

- [ ] Profile: identity block shows Reg No, series, Client ID; reissue form visible for Gym Owner only.
- [ ] Renew without checkbox: Reg No unchanged.
- [ ] Renew with checkbox + B series: new Reg No, log `source=renew`, payment FK set.
- [ ] Access Control: **Change Reg No** column persists after migrate.