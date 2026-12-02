# Incident — False expiry device blocks (2026-12-01 / 2026-12-02)

## Cause

Hourly `cron_block_expired` / `block_expired_members` chose membership with
`order_by('-start_date', '-pk').first()`. Members with two packages sharing the
same `start_date` could have the **expired higher-pk** row selected while a
longer **ACTIVE** sibling still covered today. Sweep logged
`auto: expired member (webhook sweep)` then hourly reconcile kept deleting them
from readers (`auto: reconcile blocked member still on reader`).

## Affected (production)

Software `is_device_blocked` cleared and live UNBLOCK queued for all 10 on
**2026-12-02 ~14:14 UTC** (`restore_false_expiry_blocks --live`). Readers pick
up USERINFO + saved faces on next poll.

| Member ID | Name | Reg | Picked expired end | Live end |
|---|---|---|---|---|
| 70 | Dev Soni | A13 | 2025-07-31 | 2027-03-16 |
| 101 | Akash Shah | A44 | 2026-03-02 | 2027-03-16 |
| 104 | Naitik Desai | A47 | 2026-02-14 | 2027-03-09 |
| 111 | Dhanesh Tilokani | A54 | 2025-04-30 | 2027-09-03 |
| 113 | Himanshu Variya | A56 | 2025-08-26 | 2027-05-27 |
| 114 | Chintan Soni | A57 | 2025-07-08 | 2027-07-07 |
| 205 | maulik Patel | A147 | 2026-01-03 | 2026-12-03 |
| 250 | Ruhi Upadhyay | A192 | 2026-10-19 | 2027-02-09 |
| 277 | Tumpa Bose | A219 | 2026-05-24 | 2027-11-16 |
| 434 | Niyati Patel | A376 | 2026-10-14 | 2027-07-14 |

Initial false BLOCK: **2026-12-01 15:00 UTC** (webhook sweep).

## Fix

- Skip expiry block if **any** non-transferred membership has `end_date >= cutoff`
  (`member_should_skip_expiry_block`).
- Management command: `restore_false_expiry_blocks --live`
- Tests: `members.tests.test_block_expired_sweep`
