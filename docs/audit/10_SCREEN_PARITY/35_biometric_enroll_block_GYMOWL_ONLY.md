# Member biometric enroll / block — GymOWl ONLY

| Field | Value |
|---|---|
| Path | `/members/profile/biometric?id={memberId}` |
| Explored | 2026-11-27 |
| Method | Live UI (member 650994) + SPA chunks `MemberBiometric`, `MemberBiometricConfimationModal` |
| Safety | No Block / Unblock / Add / Take FingerPrint confirm **Done**; no live device posts |

## Entry

- Member profile left nav → **fingerprints Biometric**
- Ziggy: `admin.members.biometric` → `GET members/profile/biometric`

## Layout / chrome

- Title **Biometric**; member name + **Client ID** subtitle.
- Contact info boxes: Mobile, Email, DOB, Anniversary, Emergency Contact Name/No.
- Section **Biometric Details** with action buttons (no status table / PIN list on this screen).

## Actions (observed + chunk)

| UI label | Permission gate | Confirm copy | POST (on Done) | Notes |
|---|---|---|---|---|
| **Block from Essl** | `Member Profile.block_essl` | “Are you sure to block this member in device?” | `members/block-user-essl` `{id}` | commandType `1` |
| **Unblock from Essl** | `Member Profile.unblock_essl` | “Are you sure to Un-block this member in device?” | `members/unblock-user-essl` `{id}` | commandType `2` |
| **Add Biometric** | `Member Profile.add_essl` | “Are you sure to add this member in device?” | `members/add-user-essl` `{id}` | commandType `3` — push/register user on terminal |
| **Take FingerPrint** | `Member Profile.add_fingerprint` | “Are you sure to take fingerPrint this member in device?” | `members/enroll-user-essl` `{id}` | commandType `4`; hidden when `gym.is_biomax` |

Confirm modal: centered Bootstrap modal, green check icon, title = confirm string, footer **Done** (disabled while request in flight). Button click disables that action for 30s.

## Status fields (data, not UI)

Inertia `member` includes `is_essl_blocked` (0/1), `device_token`, `emp_code`, `mobile_number`. **None of these are rendered as enrolled/blocked badges on the Biometric Details surface** — both Block and Unblock remain visible regardless of `is_essl_blocked`.

Prop `allow_push_fingerprint` present (`false` on explored gym); chunk wires commandType `5` → `members/fingertprint-user-essl` in the confirm modal but **no fifth button** in `MemberBiometric` for this build.

## Related routes (Ziggy; not exercised)

- `admin.members.fingertprint-user-essl` → POST `members/fingertprint-user-essl`
- Gym bulk: `admin.gym.bulk-push-essl`, `bulk-push-employee-essl`, `bulk-update-employee-essl`
- Setting device list: `/biometric/list` (separate screen 27)

## Empty / hardware notes

- No empty-state card when member has no templates — only the four action buttons under **Biometric Details**.
- All four actions are **live device commands** via Essl APIs (hardware-dependent).

## Permissions inventory

- `Member Profile.block_essl`
- `Member Profile.unblock_essl`
- `Member Profile.add_essl`
- `Member Profile.add_fingerprint`
