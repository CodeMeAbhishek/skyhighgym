# Cursor Prompt — Split Payment UI Test & Comparison

## Goal
Run a live UI test of the split (multi-mode) payment feature in both GymOWl and
Sky High Gym (SHG). Create **test data**, verify every behaviour listed below,
then **delete the test records** in both systems. Write a comparison gap note to
`docs/audit/10_SCREEN_PARITY/45_split_payment_ui.md`.

---

## Credentials & URLs

**GymOWl** — `https://admin.gymowl.in` — use the same login as the previous
audit (do not create a real new member; reuse the SHGTESTPAY Audit enquiry flow
to create a throwaway member that you will delete at the end).

**SHG local dev server** — `http://127.0.0.1:8000` — login as
`macwinadmin` / usual dev password (see `.env` for `DJANGO_SUPERUSER_PASSWORD`
or use the management command to reset it). Use the already-running local server
(which points at prod Supabase — read-only look is fine, but test payments WILL
write to prod; use a test member you create and delete in the same session).

---

## Phase 1 — GymOWl: split payment on new sale

1. Open GymOWl, go to **New Sale** flow. Create a throwaway member:
   - First Name: `SHGSplitTest`, Last Name: `A`, Mobile: `9900000001`, Gender:
     Male, Birth Date any date > 5 years ago. No referral, No vaccination/Aadhaar.
2. On the sale sheet, select **GYM WORKOUT 1 Month** (₹3000), trainer `skyhigh gym`,
   start date = today.
3. Leave **Discount** blank, enable **5% tax** → Payable = ₹3150.
4. **Split test A — Cash + Online UPI (full payment)**
   - Tick **Cash**: type ₹1500.
   - Tick **Online → Google Pay**: type ₹1650. Fill Mobile/UPI and Transaction ID.
   - Confirm: Amount Paid = ₹3150, Remaining = ₹0.
   - Submit. Note invoice number. Screenshot the invoice.
5. **Split test B — partial split (3 modes)**
   - Create a second throwaway member (SHGSplitTest B, mobile 9900000002).
   - Same plan + 5% tax → Payable ₹3150.
   - Tick **Cash** ₹1000, **Wallet → Paytm** ₹500, leave ₹1650 remaining.
   - Confirm remaining ≠ 0 and due-date field appears.
   - Submit. Note invoice number. Screenshot.
6. **Invoice log check**: open each invoice. For the split payment, verify:
   - How many rows appear in the payment log?
   - Does each row show its own mode?
   - Does CGST/SGST split proportionally across rows, or is it on one row?
   - What is the "Amount Paid (Inclusive GST)" per row?
   - Does the total of all rows' "Amount Paid" equal the total paid?
7. Screenshot the invoice log for both bills.

**Record all numbers from the GymOWl invoice screen** in a table.

---

## Phase 2 — SHG: split payment on registration wizard

1. Open `http://127.0.0.1:8000`, log in as macwinadmin.
2. Go to **Add Member** (registration wizard).
3. Fill Personal step: First Name=`SHGSplitTest`, Last Name=`A`,
   Phone=`9900000001`, Gender=Male.
4. Fill Plan step: pick any active 1-month package, start date = today.
5. On **Payment step**:
   - Set Amount equal to the package's rack rate.
   - Verify the **Split Payment** toggle/button appears (macwinadmin is superuser).
   - **Split test A**: click the toggle, add two rows:
     - Row 1: Mode=Cash, Amount=half the payable, Ref blank.
     - Row 2: Mode=UPI, Amount=remaining half, Ref=`UPITEST001`.
   - Confirm the "Remaining ₹0" counter reads zero.
   - If GST is enabled on the gym, enable it. Otherwise test without GST.
   - Submit. Note the invoice number. Screenshot the invoice.
6. **Split test B — partial**: create a second test member (phone 9900000002).
   - Mode=Cash ₹1000, leave rest as remaining (partial payment).
   - Submit. Note invoice number. Screenshot.
7. **Invoice log check** for each invoice: same questions as Phase 1.
   - How many rows? Mode per row? CGST/SGST split? "Amount Paid" per row total?
8. **Edit payment test**: open the first test payment's edit screen
   (`/members/payment/<id>/edit/`). Verify split rows pre-populate. Change UPI
   amount slightly, save. Confirm splits updated in DB.
9. **Sales report check**: go to Payments → Sales report, filter date = today.
   - In the **by-method** summary, do Cash and UPI both show amounts that match
     what you entered?
   - Filter by method=UPI: does the split payment appear?
   - Filter by method=Cash: does it also appear?
10. Screenshot the sales report summary panel.

---

## Phase 3 — Cleanup

**GymOWl cleanup** (safe to delete test data):
- Delete members SHGSplitTest A and SHGSplitTest B from GymOWl admin if the
  UI allows it. If only the payment can be deleted (not the member), delete the
  payments. Note which was possible.

**SHG cleanup**:
- For each test member created, go to their member detail page and delete the
  membership and payment, then delete the member. Use the standard delete flows.
- Confirm the test `PaymentModeSplit` rows are gone: open Django admin
  `http://127.0.0.1:8000/admin/members/paymentmodesplit/` and verify no rows
  remain for the test invoices.

---

## Phase 4 — Comparison & gap note

Write `docs/audit/10_SCREEN_PARITY/45_split_payment_ui.md` with these sections:

### GymOWl side
- Mode selector (checkboxes vs toggle/rows — exact UI)
- Extra fields per mode (Bank Name, UPI ID, Transaction ID, etc.)
- Invoice log format (rows per mode? proportional tax? exact column names and values from screenshots)
- Partial payment behaviour (remaining + due date)
- Validation (over-pay alert, zero amount row, etc.)
- What could NOT be tested (blocked, missing, server error)

### SHG side
- Same headings

### Gap table
A markdown table with columns: **Feature | GymOWl | SHG | Status**

Status values:
- `MATCH` — both behave identically
- `SHG_MISSING` — GymOWl has it, SHG does not
- `SHG_EXTRA` — SHG has it, GymOWl does not
- `DIFF` — both present but behaviour differs (describe briefly)

Include at minimum these rows:
- Mode selector UI (checkbox vs rows)
- Number of modes simultaneously
- Extra ref fields per mode (UPI ID, bank name, etc.)
- Invoice log rows per mode
- Proportional CGST/SGST per row
- Over-pay prevention
- Partial payment + due date
- Sales report aggregation by mode
- Edit payment pre-population of splits

### Verdict
One paragraph: does SHG's implementation match GymOWl's intent? List any
`SHG_MISSING` items that need a follow-up ticket.

---

## Rules
- **Never** send real SMS / email from GymOWl during the test.
- **Never** modify GymOWl configuration, plans, or members other than the two
  throwaway members you create.
- **Never** push or deploy SHG during this session.
- Capture REA network traces or browser screenshots as evidence for each claim
  in the gap table.
- If anything is unclear or blocked, write `BLOCKED: <reason>` in the relevant
  gap table cell rather than guessing.
