# Business Logic & Operational Rules Comparison

This document details the exact business logic rules observed in GymOwl compared to our target software implementation.

## 1. Member Identity & Biometric Terminal PIN
- **GymOwl / Sky High Gym (owner SSOT)**: GymOWl **Client Id** and machine User ID are the **10-digit mobile**. SHG: `Member.client_id` and `DeviceUserMapping.device_user_id` must match that value; Reg No is administrative only. See `11_DATA_MIGRATION/MAPPING_SHEET.md` and `.cursor/rules/biometric-client-id.mdc`.
- **Our app**: Phone stored E.164; door ops use `client_id` / `terminal_pin` / mapping (same 10 digits).
- **Mandatory Target Rule**:
  - Phone normalized E.164 and unique within the gym.
  - `DeviceUserMapping.device_user_id` = `Member.client_id` = 10-digit mobile for enroll, BLOCK/UNBLOCK, and ATTLOG match.
  - Preserve historic on-device IDs on import when already aligned; never use Reg No as PIN.

## 2. Membership Subscription Lifecycle
- **Fresh Sale**: Inception of a new subscription with invoice generation, payment capture, and device access granting.
- **Renewal Sale (`renewsale`)**: Extends member subscription from the existing expiration date (or current date if already lapsed).
- **Resale (`resale`)**: Sells an unexpired package from an inactive member to a new prospect.
- **Transfer (`transfer-membership`)**: Reallocates remaining days to another member file.
- **Freeze (`freeze-membership`)**: Pauses subscription countdown for an approved duration. Temporarily blocks device access during freeze period.
- **Add-On Days (`addon-date-days`)**: Extends subscription expiration date without creating a financial charge.

## 3. GST Tax Calculation & Invoicing
- **SAC Code**: `999723` (Physical fitness and gymnasium services).
- **Tax Rates**: 18% GST (9% CGST + 9% SGST for intra-state supply in Gujarat).
- **Invoice Numbering**: Sequential format: `[PREFIX]/[FINANCIAL_YEAR]/[SEQUENCE]` (e.g. `SHGF/2026-27/251`).
- **Balance Due Tracking**: Unpaid amounts generate a `balance_due_date` and appear on the Balance Due Report.

## 4. Referral Reward Logic
- **Observed Rule in Our App**: If a new member purchases a subscription of at least 12 months, the referring member receives **+1 complimentary month** added to their active membership.
- **Enforcement**: Must be automated via background signal upon payment completion of a qualifying 12-month package.
