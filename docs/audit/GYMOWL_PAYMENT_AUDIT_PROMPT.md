# GymOWl Payment System — Deep Audit Prompt for Cursor

## Goal
Fully reverse-engineer GymOWl's payment system so we can build the same thing in Sky High Gym (SHG) — matching every feature exactly, without dropping SHG's extra fields, permissions, and logic.

The output must be a single reference document:
`docs/audit/10_SCREEN_PARITY/44_payment_system_deep.md`

---

## Login
URL: https://admin.gymowl.in
Credentials: **[paste here before running]**

> SAFETY: Never click Save / Submit / Send on GymOWl. Read-only observation only. Use REA `capture_web_screenshot` or Playwright screenshots at every step.

---

## Phase 1 — Add New Member (full payment flow)

1. Navigate to Add Member (or equivalent new-registration flow).
2. Screenshot every step of the wizard.
3. On the payment step, capture:
   - All payment mode options (Cash, UPI, Card, Cheque, etc.)
   - Whether multiple modes can be selected at once (split payment)
   - Fields shown per mode (transaction ID, bank name, cheque number, approval code, UPI ref, etc.)
   - GST / tax toggle — where it appears, what it controls
   - Coupon / discount field — where, what validations
   - Partial payment / balance due option — is there a "pay later" toggle?
   - Surcharge / late fee field
   - Any "remarks" or "comments" field
   - Invoice number auto-generation — prefix, series, year format
4. Use REA `capture_web_screenshot` + `inspect_web_page` to read the DOM.
5. Use browser DevTools (Network tab) to capture the POST payload when a payment is submitted — record every field name and value.
6. Record the JSON/form payload in the output document.

---

## Phase 2 — Add / Edit Payment on Existing Member

1. Open any existing active member's profile.
2. Go to their Payments section.
3. Screenshot the payments list — columns, action buttons (Edit, Delete, Invoice, Refund…).
4. Click "Add Payment" — capture the form in full detail (same field checklist as Phase 1).
5. Click "Edit Payment" on an existing row — note which fields are editable vs locked, and any audit trail shown.
6. Click "Delete Payment" — but DO NOT confirm. Screenshot the confirmation dialog only. Note what warning it shows (cascade effects on membership status?).
7. Add Refund — if present, capture the refund form fields and logic.
8. Capture the Network POST for Edit and for Add (read-only observation only — do not submit).

---

## Phase 3 — Collect Dues / Partial Payment

1. Find a member who has a balance due (rem_amount > 0) OR create the scenario by reading the UI carefully.
2. Screenshot the "Collect Dues" or "Pay Balance" UI — where does it appear? Modal? Inline form? Separate page?
3. Capture the fields: amount collected, payment mode, whether split is allowed, whether a new invoice number is generated or the original is amended.
4. Screenshot the invoice for the original partial payment and the dues receipt — are they separate invoices or one amended invoice?
5. Network POST payload for dues collection.

---

## Phase 4 — Renewal Flow

1. Open an expired or near-expiry member.
2. Click Renew.
3. Screenshot every step — package selection, start date, payment step.
4. On the payment step: same field checklist as Phase 1. Note anything different from new-registration payment.
5. Does renewal allow partial payment?
6. Network POST for renewal payment.

---

## Phase 5 — Upgrade / Freeze / Transfer

For each of the three:
1. Find a suitable member (or read the UI carefully without acting).
2. Screenshot the form in full.
3. Payment section on each — same field checklist. Note if payment is mandatory or optional.
4. Any fee calculation logic visible (upgrade delta, freeze charge formula, transfer fee)?
5. Network POST payload (observe only).

---

## Phase 6 — GST / Tax Settings

1. Navigate to Settings → Tax / GST configuration.
2. Screenshot all fields: tax rate fields, GSTIN field, tax label customisation, per-plan tax override if any.
3. On an invoice, show where CGST / SGST appear — are they separate line items above the total, or inside the total?
4. Capture a Tax Invoice and a plain Invoice (non-GST) — screenshot both and note every difference in the template.
5. Does GymOWl support multiple tax rates per plan, or one global rate?
6. Where is the member's GSTIN collected? Is it on the invoice?

---

## Phase 7 — Invoice Templates & Formats

1. Open at least 4 different invoice types and screenshot each:
   - New registration (full payment, with GST)
   - New registration (partial payment, with GST)
   - Dues / balance receipt
   - Renewal invoice
   - Upgrade invoice
   - Freeze / transfer invoice (if they have a fee)
   - Refund receipt
2. For each invoice, note every line item shown in the totals box — exact label text and position.
3. Does the invoice show payment mode? Multiple modes on one line?
4. Is there a "Received by" / staff name field?
5. Print layout — A4, A5, thermal? Any size toggle?
6. Send invoice by email / WhatsApp — capture those flows and the email template if visible.

---

## Phase 8 — Reports & Payment Analytics

1. Navigate to Reports → Sales / Payments.
2. Screenshot the report filters (date range, mode, member, plan type, etc.).
3. Screenshot the summary table — does it break down by payment mode (Cash total, UPI total, Card total)?
4. Export to Excel — download and open it. List every column in the export.
5. If there is a "Payment Splits" or multi-mode export, capture that sheet too.

---

## Phase 9 — Permission / Role Matrix for Payments

1. Navigate to Settings → Roles / Permissions.
2. Screenshot the permission matrix for the payment-related actions:
   - Add payment
   - Edit payment
   - Delete payment
   - Apply discount / coupon
   - Allow partial payment
   - Split payment across modes
   - Add refund
   - View invoice
   - Send invoice email / WhatsApp
3. Note which roles have each permission by default.

---

## Phase 10 — REA Code Capture

For each of the following pages, use REA `inspect_web_page` with `include_script_sources: true` to capture the JavaScript logic:

- The payment form page (new registration step)
- The add payment modal / page
- The invoice page

Specifically look for and extract:
- The function that calculates GST / tax amount live as the user types
- The function that validates split-mode amounts sum to the total
- The function that generates or formats the invoice number
- Any client-side rules about which fields are shown per payment mode
- API endpoint URLs called (from Network observations)

Record function names, file paths, and the logic as pseudocode in the output doc.

---

## Output Format

Write everything to:
`docs/audit/10_SCREEN_PARITY/44_payment_system_deep.md`

Structure:
```
# GymOWl Payment System — Deep Audit

## 1. Add Member — Payment Step
### Fields
### Split Payment
### GST
### Network payload

## 2. Add / Edit / Delete Payment
...

## 3. Collect Dues
...

## 4. Renewal
...

## 5. Upgrade / Freeze / Transfer
...

## 6. GST Settings
...

## 7. Invoice Templates
...

## 8. Reports
...

## 9. Permission Matrix
...

## 10. JS Logic Captured via REA
...

## 11. Gap Analysis vs SHG
### Present in GymOWl, missing in SHG
### Present in SHG, not in GymOWl (keep these)
### Exact parity already
```

For the gap analysis, compare against SHG's known fields and screens — SHG extras to keep:
- `PaymentHistory.apply_taxes`, `cgst_amount`, `sgst_amount` (per-payment tax stamp)
- `PaymentHistory.refers_to` (refund linkage)
- `PaymentHistory.payment_type` (GYM/PP/FREEZE/UPGRADE/RESALE/TRANSFER)
- `PaymentInvoiceLine` multi-plan lines
- `rem_amount` tracked on the original payment (zeroed by collect_dues)
- Balance-mode toggle on invoice (issued vs current)
- Developer account protection (`is_developer_account()`)
- RBAC `PermissionMatrix` with 8 job roles and `has_model_permission()`
- Biometric block/unblock triggered by membership status

Do not suggest removing any of these — only add what GymOWl has that SHG lacks.
