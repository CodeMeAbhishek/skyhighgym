# 47 — Remaining amount due date → biometric BLOCK / UNBLOCK

Date: 2026-12-03  
Scope: SHG only (GymOWl has balance due dates in sale UI; biometric push is SHG hardware)

## GymOWl

- Sale / renew sheet: remaining amount + due date when balance left unpaid.
- Balance Due report tracks outstanding.
- Reader access policy for unpaid dues not inventoried on GymOWl admin in this pass (SHG owns eSSL ADMS).

## SHG (before)

- Sale / renew / add-payment already store `PaymentHistory.rem_amount` + `rem_amount_due_date`.
- `ScheduledDeviceBlock` only covered **membership expiry** (`end_date + 1 day` 05:00 IST).
- Collect dues zeroed `rem_amount` but did not touch readers.
- Renew auto-UNBLOCK could restore access even with overdue rem.

## SHG (after)

| Gap | Status |
|-----|--------|
| Schedule BLOCK from rem due date while rem > 0 | **closed** — `KIND_PAYMENT_DUE` on `ScheduledDeviceBlock` |
| Fire via same cron/webhook/punch path as expiry | **closed** — `execute_pending_scheduled_blocks` |
| Block even if membership still Active | **closed** — payment-due path skips active-membership cancel |
| Clear rem → cancel pending + UNBLOCK | **closed** — `sync_payment_due_device_access` |
| Renew must not wipe payment-due rows | **closed** — `cancel_scheduled_blocks` only cancels `MEMBERSHIP_EXPIRY` |
| Renew auto-UNBLOCK skips overdue rem | **closed** — `member_has_overdue_payment_due` |

### Wire commands (unchanged)

- BLOCK = `DATA DELETE USERINFO` via `queue_device_command` (keeps `DeviceBioTemplate`)
- UNBLOCK = USERINFO + saved BIODATA via same helper
- No BIODATA bulk query

### Hook points

- Add member sale (`member_create`)
- Renew / PP payment rows
- Upgrade payment
- Add payment / edit payment
- Collect dues (after original `rem_amount` → 0)

### Timing

- Payment due: **due date at 05:00 IST** (gym open). If due morning already passed at save time, BLOCK queues immediately.
- Membership expiry: still **end_date + 1 day** at 05:00 IST.

## Post-implement verification

- Unit: `members.tests.test_payment_due_device_blocks` — 5/5 OK (`--keepdb`).
- Live reader: not exercised on Nayan (pk 1318); dry-run / DEVICE_COMMANDS_LIVE path uses existing queue.
- Migration: `0068_scheduled_block_payment_due` applied on connected DB.
