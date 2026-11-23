# Business Logic & Operational Rules Comparison

This document details the exact business logic rules observed in GymOwl compared to our target software implementation.

## 1. Member Identity & Biometric Terminal PIN
- **GymOwl**: Members have a Client ID and a 10-digit mobile number. When pushed to the eSSL terminal, GymOwl provisions a distinct terminal user ID/PIN.
- **Our Current App**: The Add Member UI couples phone to terminal PIN (*“Phone (unique — biometric PIN)”*).
- **Mandatory Target Rule**:
  - `Member.phone_e164` must be normalized and unique within the gym tenant.
  - A separate `DeviceUserMapping` entity maps `member_id` to `device_user_id`.
  - Migration must preserve historical terminal user IDs without renumbering.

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
