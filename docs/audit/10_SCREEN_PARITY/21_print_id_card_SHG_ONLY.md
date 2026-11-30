# 21 — Print ID Card (SHG ONLY)

Date: 2026-11-26  
Paths: `/members/32/` (Parity Tester), code under `members/` / `gym_manager/brand.py`  
No GymOWl browsing in this pass.

## Member detail

Row Options / chrome: Edit, WhatsApp, Upgrade, Resale, Add-On Days, Transfer, Convert, Freeze, Delete  

**Missing:** Print ID Card CTA and any ID-card preview/print surface.

## Closest existing pieces

| Asset | Notes |
|-------|--------|
| `Member.reg_no`, name, phone, email, DOB, photo (Cloudinary) | Identity for card front |
| `MemberMembership` package/plan, start/end, program_type | Enrolled / valid till / duration |
| `PaymentHistory` invoice_number, amount, payment_method | Reverse receipt/fees/payment |
| `gym` brand context | Name, logo, address, GSTIN, contact, signature |
| Invoice print (`invoice.html`) | Print CSS pattern (`@media print`) |

## Empty / MISSING

- No `/members/.../id-card/` preview or print URL
- No blood-group field on Member (show —)
- No batch field (optional show program / —)
