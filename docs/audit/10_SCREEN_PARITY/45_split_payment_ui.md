# 45 — Split payment UI

Live test on 03-12-2026. Throwaway people only. No SMS or email was sent.

## GymOWl side

### Mode selector

Checkboxes in one row: Online, Wallet, Cheque, Cash, Other. Several can be on at once. Each ticked mode opens its own amount box.

Online then asks "Payment is done via": NEFT, RTGS, IMPS, Credit Card, Debit Card, Google Pay, BHIM, Juice.

Wallet asks the same kind of list: Paytm, MobiKiwik, PhonePe.

### Extra fields per mode

| Mode chosen | Fields that appear |
|---|---|
| Cash | Amount only |
| Online → Google Pay | Amount, Mobile / UPI / Aadhaar, Transaction ID |
| Wallet → Paytm | Amount, Mobile / UPI / Aadhaar, Transaction ID |
| Other | Amount only |

### Numbers saved

Plan both times: GYM WORKOUT 1 Month ₹3000, 5% tax, payable ₹3150.

**SHGF/2026-27/313** (full). Cash ₹1500 + Google Pay ₹1650. Remaining ₹0.

| Face | Value |
|---|---|
| Grand Total | ₹3150.00 |
| Paid | ₹3150.00 |
| Balance | ₹0 |

One payment-log row, not one row per mode:

| Amount | CGST | SGST | Amount Paid (Inclusive GST) | Payment Mode |
|---|---|---|---|---|
| ₹3000.00 | ₹75.00 | ₹75.00 | ₹1500.00, ₹1650.00 | Cash, Google Pay |

Tax sits on the whole bill. The two amounts share one cell. Their sum equals Paid.

**SHGF/2026-27/314** (partial). Cash ₹1000 + Paytm ₹500. Remaining ₹1650. Due date 10-12-2026.

| Face | Value |
|---|---|
| Grand Total | ₹3150.00 |
| Paid | ₹1500.00 |
| Balance | ₹1650.00 |

One log row:

| Amount | CGST | SGST | Amount Paid (Inclusive GST) | Payment Mode |
|---|---|---|---|---|
| ₹1428.58 | ₹35.71 | ₹35.71 | ₹1000.00, ₹500.00 | Cash, Paytm |

The ₹1500 taken is one inclusive receipt (₹1428.58 + ₹35.71 + ₹35.71). CGST and SGST are not split across the two modes. Balance is payable minus cash taken.

### Partial payment

Remaining is payable minus the sum of the mode amounts. When that is above zero, Remaining Amount Due Date appears. The bottom figure is the cash being taken now, labelled Total Amount (Tax Inc.), and the submit button shows that same figure (`₹1500 Submit` on the partial bill).

### Validation

- Cash ₹4000 against payable ₹3150: alert "Amount exceeds payable amount", and the amount box is cleared.
- Other ticked with amount 0: no alert. Amount Paid stays at the real sum. Unticking Other removes the box.

### What could not be tested

Member delete is not on the member-list menu (View Profile, Vaccination, Add Note, Schedule Followup). A paid bill on the member Payment History menu only offers View Invoice. Delete is on the Payments list. Both test payments were deleted from there. The member profiles were left in place. After the delete, member 849055's profile URL rendered a blank page, so a second look for a member-delete control could not be finished.

## SHG side

### Mode selector

A button, "Split payment across modes", on the registration payment step and on Edit Payment. Opening it adds two rows. Each row is Mode, Amount, and one optional "Ref / UPI / Cheque No." Modes: Cash, UPI, Card, Cheque, Bank Transfer, Online, Wallet, Other. "Add another mode" appends a row. The badge reads `Remaining ₹…` against the Amount paid field, and turns red with "Exceeds total by ₹…" when the rows go over that amount.

### Extra fields per mode

One shared ref box. There is no separate Bank Name, card type, or Transaction ID per row. The single Transaction ID on the payment form stays outside the rows.

### What the registration wizard stored

Test A: GYM WORKOUT 1 Month ₹3000, Apply Taxes on, rows Cash ₹1500 and UPI ₹1500 with ref `UPITEST001`. The screen badge read Remaining ₹0.00 and Continue was allowed.

The invoice that was created did not contain those rows. Comment text "SHG split test A cash 1500 + upi 1500" was saved. The payment row was a single Cash payment of ₹3000, remaining ₹0. The split fields are not part of the payment form's saved fields, and the last wizard step posts only the device confirmation, so the rows never reach the payment.

### Invoice after the split was saved from Edit Payment

Edit Payment for that bill opened with the split toggle closed and method Cash. Rows were added there (Cash ₹1600, UPI ₹1400, ref `UPITEST001`) and saved. They were then on the payment.

Bill face:

| | |
|---|---|
| Plan | ₹3000.00 |
| CGST 3% / SGST 3% | ₹90.00 / ₹90.00 |
| Grand Total | ₹3000.00 |
| Payable | ₹3180.00 |
| Amount Paid | ₹3180.00 |
| Balance | ₹0.00 |

Payment log, two rows:

| Amount | CGST | SGST | Amount Paid | Mode |
|---|---|---|---|---|
| ₹1509.43 | ₹45.29 | ₹45.28 | ₹1600.00 | Cash |
| ₹1320.76 | ₹39.62 | ₹39.62 | ₹1400.00 | UPI |

Each mode amount is treated as already including 6% GST. The two Amount Paid cells add up to ₹3000. The bill face says Amount Paid ₹3180. Those two totals are not the same number.

### Partial payment

Test B: Amount paid ₹1000, method Cash, no split. The form set Remaining to ₹2000.00 and accepted due date 10-12-2026.

Invoice face: Payable ₹3180.00, Amount Paid ₹1060.00, Balance ₹2120.00. Log: Amount ₹1000, CGST ₹30, SGST ₹30, Amount Paid ₹1060, Cash. Tax is added on top of the cash taken, and the unpaid ₹2000 is also shown with tax (₹2120).

### Validation

Rows of ₹2000 + ₹2000 against an amount of ₹3000: badge "Exceeds total by ₹1000.00", and Continue is blocked with "Split amounts must add up to ₹3000.00. Currently ₹4000.00." The boxes are not cleared. A split is not allowed to be a partial of the amount field. Partial pay is the Remaining Amount field, and that path is one method.

### Sales report

Filtered to the test name on 03-12-2026, after the edit save:

- By method: CASH ₹2600.00 (2) · UPI ₹1400.00 (1)
- ₹2600 is the ₹1600 cash part plus the ₹1000 partial. ₹1400 is the UPI part.
- The table still shows the split bill as one row, method CASH, amount ₹3000.
- Method = UPI includes that bill, and the summary still lists both CASH ₹1600 and UPI ₹1400 for it.

### Edit pre-population

Opening Edit before any split rows existed showed the toggle closed. After a successful edit save, the rows are the stored source. Re-opening was not repeated; the saved rows were read back from the payment (Cash ₹1600, UPI ₹1400, ref `UPITEST001`).

### Cleanup and the missing table

`members.0067_paymentmodesplit` was not applied, so the invoice, Edit Payment, the sales report, and member delete all failed with `relation "members_paymentmodesplit" does not exist`. That migration was applied so the test could finish. It only creates the split table.

Both test members were then deleted from the confirm-delete page. Split rows left behind: 0. No device command was queued for the test phone numbers. The enroll attempt during create was a dry run.

## Gap table

| Feature | GymOWl | SHG | Status |
|---|---|---|---|
| Mode selector UI | Checkboxes, one amount box each | Toggle that opens rows | DIFF |
| Number of modes at once | All five can be ticked | Two rows at open, more can be added | MATCH |
| Extra ref fields per mode | Via-list plus UPI/mobile and transaction id, or bank and cheque fields | One optional ref on the row | SHG_MISSING |
| Invoice log rows per mode | One row; modes and amounts are comma-separated in two cells | One row per mode, after a split has actually been saved | DIFF |
| Proportional CGST/SGST per row | No. One tax pair for the money taken, or for the whole bill when it is paid in full | Yes. Each row pulls 6% back out of that mode's amount | DIFF |
| Bill face vs log | Paid on the face equals the sum of the Amount Paid cell | Face says ₹3180 paid; the two log rows add up to ₹3000 | DIFF |
| Over-pay prevention | Alert, and the amount box is cleared | Badge plus a submit block. The typed numbers stay | DIFF |
| Partial payment + due date | Mode amounts may sum to less than payable. Due date appears | Split rows must equal Amount paid. Remaining and a due date are a separate single-method path | DIFF |
| Tax rate on this gym | 5% chosen on the sale (2.5 + 2.5), added on top of the plan | Package rate 6% (3 + 3). The invoice face adds it on top of ₹3000 | DIFF |
| Sales report by mode | Not opened in this pass | By-method totals include each split part. A method filter still returns the whole payment | SHG_EXTRA |
| Edit payment pre-population | Not opened | Toggle is closed when no rows were stored. Rows saved from Edit are on the payment | DIFF |
| Wizard actually stores the split | Sale submit sends the payments list and the invoice matches it | Registration Continue drops the rows. The invoice is a single Cash payment | SHG_MISSING |

## Verdict

GymOWl's split is several amounts on one receipt line, with one tax figure for the money taken, and the bill paid matches that money. SHG's editor can store one row per mode and the sales report adds those rows up by method, which GymOWl's single log line does not do. The registration wizard does not keep the rows, so a new member's invoice ignores the split that was on screen. The follow-up is to post the split with the member create, and to make the invoice paid figure equal the sum of the log rows.
