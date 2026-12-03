# GymOWl Payment System — Deep Audit

Captured 2026-12-03 on `https://admin.gymowl.in`. Read of the live New Sale form, then one authorised test sale. No other member was edited.

Test record (safe to delete from Payments): **SHGTESTPAY Audit**, bill **SHGF/2026-27/310**, payment id 1516399, Fresh Payment, Cash.

## 1. Add Member — full flow

### Entry

Dashboard search **Search & Create "New Sales"** → buttons **New Sale** and **New Enquiry**.

**New Sale** opens a modal. The typed search is copied into First Name. Submit does not create the member. It POSTs `dashboard/create-enquiry` and opens `enquiry/sale?enquiry_id=`.

### Identity modal (required marked *)

| Field | Notes |
|---|---|
| First Name* | Letters, numbers, spaces |
| Last Name* | |
| Mobile Number* | |
| Email Address | Optional |
| Gender* | Male / Female |
| Birth Date* | Cannot be within the last 5 years |
| Member Referral* | Searchable member list. Label is required; this test saved with no referral chosen |
| Remark / Summary | Optional |
| Residential Address | Optional |

Actions: Cancel, Submit.

### Sale sheet — UI workflow

One fullscreen sheet, top to bottom. Nothing is saved until the orange bar at the bottom. Close (X) leaves the enquiry open.

1. **Header.** Enquiry name, Enquiry ID, Last Client ID.
2. **Add New Member** (optional). A small dialog for a second person on the same bill: Mobile Number*, Member Name*, Email Address*, Gender* (Male / Female), then **Add Member**. Not used on the test sale.
3. **Required Details.** Two columns: Client ID, Mobile Number*, Email, Emergency Contact Name, Emergency Contact Number, Aadhar No., GSTIN No., Firm Name, Firm Employee Name, Invoice Date (today already filled), Payment Date, Member/Employee Referral, Firm Address.
4. **Documents.** Vaccination* Yes/No and Aadhaar Card* Yes/No, each with an upload box (jpg, jpeg, png, pdf, about 100–150 kb). Upload stays blocked until Yes is chosen.
5. **Plan tabs.** General Training, Personal Training, Complete Fitness, Group EX, Transformation. **Clear Selected** sits on the right. On this gym only two tabs have rows:
   - General Training: GYM WORKOUT 1 / 3 / 6 / 12 Month at 3000 / 7000 / 11000 / 18000
   - Personal Training: 1 Month 9000, 2 Month 18000, 3 Month 25000
   - Complete Fitness, Group EX, and Transformation show the column headers and no plans
6. **Pick a plan.** One radio in General, Personal, Complete Fitness, and Transformation. Group EX uses checkboxes so more than one class can be on the same bill. Trainer and Start Date stay grey until that row is selected. The save still rejects the bill if the trainer is empty.
7. **Comment** on the left, under the plan table.
8. **Payment modes** on the same row: Online, Wallet, Cheque, Cash, Other. Tick one or more. Each ticked mode grows its own amount box and the extra fields listed below.
9. **Totals on the right**, updating as the plan, discount, subtotal, surcharge, coupon, and tax change: Selected Plans Total, Total Discount, Subtotal, Surcharges, Payable Amount, Coupon Code + Apply, Apply Taxes* with Select Tax, CGST / SGST, Total Taxes, Amount Paid, Remaining Amount, Total Amount.
10. **Orange bar.** “I want to make payment and generate invoice” and **₹ {amount paid} Submit**. With nothing selected the button reads **₹0 Submit**.

### Sale sheet (where the member is actually created)

Fullscreen **New Sale**. Header shows the enquiry name, Enquiry ID, Last Client ID, and **Add New Member** (extra person on the same sale).

Billing fields: Client ID, Mobile Number*, Email, Emergency Contact Name, Emergency Contact Number, Aadhar No., GSTIN No., Firm Name, Firm Employee Name, Firm Address, Invoice Date (prefilled today; can be locked by gym setting), Payment Date, Member/Employee Referral.

Vaccination* and Aadhaar Card* are Yes/No. Yes expects a jpg/jpeg/png/pdf upload, about 100–150 kb. This test used No / No.

Plan tabs: General Training, Personal Training, Complete Fitness, Group EX, Transformation. One radio per tab except Group EX, which is multi-select. Columns: Name, Duration, Trainer, Cost, Start Date. Trainer and start date stay disabled until that plan is selected.

**Clear Selected** reloads the sale.

This gym's General Training prices: 1 Month 3000, 3 Month 7000, 6 Month 11000, 12 Month 18000.

Server rule seen on submit: a trainer is required (`Please select trainer in Fitness Membership plan.`) even though the field is not starred.

### Submit

Button label is **₹ {amount paid} Submit**, under the line "I want to make payment and generate invoice".

POST `enquiry/close` with the sale state and `payments` array. Success opens `payment/invoice-detail?id=`. That call creates the member, the membership, the invoice, and closes the enquiry.

### Network shape (client state, not a guessed payload)

```
payments: [{ mode, amount, details }]
mode: 1 Online, 2 Wallet, 3 Cheque, 4 Cash, 5 Other
details depend on the subtype below
sale totals: plan_total, final_discount, coupon_discount, reverse_price,
  sur_charge, tax_per, is_tax, cgst, sgst, sub_total, pay_amount,
  paid_amount, remaining_amount, due_date
```

## Payment field conditions

Modes are checkboxes. Several can be on at once (split). Each selected mode has its own Amount. The sum of amounts cannot exceed Payable Amount; the field is cleared and an alert is shown. Amount Paid is that sum. Remaining Amount = Payable − Amount Paid. If remaining is above 0, **Remaining Amount Due Date** appears.

| Mode | Extra fields |
|---|---|
| Online → NEFT, RTGS, IMPS | Bank Name*, Transaction ID* |
| Online → Credit Card, Debit Card | Type of card: Visa, Master Card, Zeta, Rupay, Bajaj Finserv, AMEX. Approve Code |
| Online → Google Pay, BHIM | Mobile No. / UPI Id / Aadhar No., Transaction ID |
| Online → Juice | Transaction ID |
| Wallet → Paytm, MobiKwik, PhonePe | Mobile No. / UPI Id / Aadhar No., Transaction ID |
| Cheque | Cheque No, Bank Name |
| Cash | Amount only |
| Other | Amount only |

Totals column:

| Control | Behaviour |
|---|---|
| Selected Plans Total | Sum of selected plan prices |
| Total Discount | Cannot exceed plan minus coupon. Blocked with a toast |
| Coupon Code + Apply | POST `coupon/apply` with code, plan total, and remain amount. Remove clears it. Hidden while a reverse subtotal is in use |
| Subtotal | This is a reverse price, not a display. Typing the figure the customer will pay back-calculates discount and tax |
| Surcharges | Percent of the subtotal, added into Payable Amount |
| Apply Taxes* | Off, or 5%, or 18%. Split in half as CGST and SGST |
| Total Amount | Equals Amount Paid. Shows "(Tax Inc.)" when tax is on |

### Two tax paths (both confirmed on the 3000 plan)

**Tax on top** (Subtotal left blank). Tax is added to plan − discount − coupon.

| Rate | CGST | SGST | Payable |
|---|---|---|---|
| 5% | 75.00 | 75.00 | 3150.00 |
| 18% | 270.00 | 270.00 | 3540.00 |

**Reverse subtotal** (cashier types the amount to collect). Payable becomes that typed amount. Tax is pulled out of it. Typing 3000 with 18% on produced payable 3000 and CGST/SGST 228.81 each (3000 / 1.18). The gap between (plan + tax-on-plan) and the typed amount is stored as the discount. That is why some older bills show a discount equal to the tax and a payment log whose Amount + CGST + SGST equals the plan price.

Partial check, not saved: Cash 1000 against an 18% payable of 3540 left Remaining 2540 and showed the due-date field.

### Saved test invoice (tax on top, 5%, cash)

Bill **SHGF/2026-27/310**. Payment Type: Fresh Payment. Series is prefix `SHGF`, financial year, then a running number (previous bill on this gym was 309).

| Line | Value |
|---|---|
| Plan | GYM WORKOUT, 1 Month, 25 sessions, 03-12-2026 to 02-01-27, ₹3000.00 |
| Selected Plans Total | ₹3000.00 |
| Grand Total | ₹3150.00 |
| Discount | ₹0.00 |
| Surcharge(%) | ₹0.00 |
| Paid Amount | ₹3150.00 |
| Payment log Amount | ₹3000.00 |
| CGST / SGST | ₹75.00 / ₹75.00 |
| Amount Paid (Inclusive GST) | ₹3150.00 |
| Payment Mode | Cash |
| Received by | Admin |

The log column "Amount Paid (Inclusive GST)" is the receipt plus CGST and SGST. On a full payment the plan price itself did not include GST. On a part payment the receipt is split as if that cash already includes GST.

### Numbers typed on SHGTESTPAY Audit and saved

Plan used each time: GYM WORKOUT 1 Month, ₹3000, trainer skyhigh gym, start 03-12-2026. Tax rate 5% (CGST 2.5 + SGST 2.5).

**Form, before save**

| What was typed | What the screen showed |
|---|---|
| Plan only | Payable ₹3000.00, tax ₹0 |
| Discount ₹500 | Payable ₹2500.00 |
| Discount ₹500 and 5% tax | CGST ₹62.50, SGST ₹62.50, tax ₹125.00, payable ₹2625.00 |
| That, plus surcharge 10% | Tax stays ₹125.00. Payable becomes ₹2887.50 (10% of ₹2625 added after tax) |
| Subtotal ₹2500 with 5% tax still on | Discount rewrites itself to ₹650.00. Payable ₹2500.00. CGST/SGST ₹59.52 each, tax ₹119.04. Coupon box hides |
| Cash ₹1000 against payable ₹2625 | Amount paid ₹1000, remaining ₹1625, due date appears. The big total at the bottom shows ₹1000 (Tax Inc.), which is the cash being taken now |
| Cash ₹99999 | Alert "Amount exceeds payable amount", amount box cleared |
| Discount ₹4000 | Cleared. A discount cannot be larger than the plan |

**Bill SHGF/2026-27/311** (saved). Discount ₹500, 5% tax, cash ₹1000, balance due 10-12-2026.

| Face | Value |
|---|---|
| Plan | ₹3000.00 |
| Grand Total | ₹2625.00 |
| Discount | ₹500.00 |
| Paid | ₹1000.00 |
| Balance | ₹1625.00 |
| Log Amount / CGST / SGST / Amount Paid | ₹952.38 / ₹23.81 / ₹23.81 / ₹1000.00 |

**Bill SHGF/2026-27/312** (saved). Subtotal typed as ₹2500, 5% tax, cash ₹2500, nothing left due.

| Face | Value |
|---|---|
| Plan | ₹3000.00 |
| Grand Total | ₹2500.00 |
| Discount | ₹650.00 (written by the form, not typed) |
| Paid | ₹2500.00 |
| Log Amount / CGST / SGST / Amount Paid | ₹2380.96 / ₹59.52 / ₹59.52 / ₹2500.00 |

### Rule the client is matching

Bill total, when Subtotal is left blank:

`payable = (plan − discount − coupon) + tax`, tax = that net × rate, split half CGST and half SGST. A surcharge percent is applied after that, on the figure that already includes tax. 10% of ₹2625 is ₹262.50, so payable ₹2887.50, and the ₹125 tax does not change.

Bill total, when a number is typed in Subtotal: that number is the payable. Discount is rewritten to `(plan × (1 + rate)) − subtotal`. For ₹3000 at 5%, plan-with-tax is ₹3150, so a ₹2500 subtotal forces discount ₹650.

Every receipt line then splits the cash taken, at the same rate:

`tax = cash − cash / (1 + rate)`, each of CGST and SGST is half of that tax rounded to paise, and Amount is cash minus those two. A full payment of the tax-on-top total lands on the same paise as "tax added to the net". A part payment does not: ₹1000 of the ₹2625 bill is stored as ₹952.38 + ₹23.81 + ₹23.81. Balance on the bill is payable minus cash taken (₹2625 − ₹1000 = ₹1625), not the pre-tax remainder.

Invoice chrome also shows Invoice Date, GST number, SAC 999723, Place of Supply Gujarat, Bill From, Bill To, Comments, terms, and Generate & Print Invoice.
