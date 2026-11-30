# 17 — Membership freeze (+ biometric block)

| Field | Value |
|-------|--------|
| Date | 2026-11-26 |
| GymOWl paths | Membership row → Freeze / UnFreeze; `/configurations` Allow Freeze; Biometric → Block/Unblock Essl |
| SHG paths | Member detail Freeze/Unfreeze; `/members/membership-settings/`; `/members/<pk>/biometric/` |

## GymOWl (REA)

- Freeze Plan UI: start/end dates, remark, frequency, optional Freeze Charge + invoice (`POST members/freeze-plan`)
- UnFreeze: remark (`POST members/unfreeze`)
- Block/Unblock from Essl: separate Biometric tab (`POST members/block-user-essl` / `unblock-user-essl`)
- Freeze SPA chunk has no Essl block calls — device deny is a distinct action

## SHG

- Freeze form: start/end, reason, optional fee + invoice, optional “also block device”
- Settings: allow / min-max days / frequency / default fee / require fee
- Entry: frozen memberships excluded from `member_has_active_membership`
- Auto job: `process_membership_freezes` activates scheduled + ends past planned end
- Early unfreeze: extends only by days used (clawback of unused planned days)
- Active membership list excludes frozen/pending
- Biometric page: software Block/Unblock + command log (live Essl gated by `DEVICE_COMMANDS_LIVE`, default off)
- Freeze history table on member detail

## Gap matrix

| Gap | Status |
|-----|--------|
| Pause + extend end date | closed |
| Policy settings | closed |
| Entry deny while frozen | closed |
| Auto-unfreeze job | closed |
| Scheduled start | closed |
| Freeze fee + invoice | closed |
| Freeze history | closed |
| Optional block-on-freeze | closed |
| Essl Block/Unblock UI | closed (software / dry-run) |
| Live Essl push | deferred — requires `DEVICE_COMMANDS_LIVE` + Fly adapter |

## Post-implement verification

- [x] Settings page loads; Membership Settings in Setting nav
- [x] Freeze form shows fee + also-block controls
- [x] Frozen member fails `member_has_active_membership`
- [x] `process_membership_freezes` command present
- [ ] Live Essl block on terminal — deferred (safety)
