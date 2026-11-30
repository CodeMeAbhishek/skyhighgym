# Screen 13 — Coupon Management (GymOWl ONLY)

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/coupon/coupon-list` |
| Related | `https://admin.gymowl.in/report/coupon-report` |
| Explored | 2026-11-25 (Cursor browser + page JS `CouponList-*.js`; no save/delete) |
| Side | **GymOWl only** |

## Nav placement

- **Business Setting → Coupon Management** (peer of Payments, Expenses, Trial Management, Group Classes)
- **Reports → Coupon Report** (usage / redemptions)

## Coupon Management — layout

- Title: Coupon Management
- Primary CTA: **Add Coupon** (right drawer / side panel — not a full page)
- Filters: Search · Coupon Type · Status Type · Date · Apply · Clear
- Table: Coupons
- Pagination: Previous / page / Next · Rows per page (default 5)

### Table columns

| Column | Notes |
|---|---|
| Coupon Code | e.g. SUMMER25 |
| Coupon Description | Free text |
| Coupon Type | Flat / Percentage (filter + form use same enum) |
| Discount Type | Shown in list (pairs with type / value) |
| Valid till date | Expiry |
| Status | Active / Deactivated / Expired |
| No. of Coupons | Redemption inventory / max uses |
| Action | Status control (update-status API) |
| Options | Edit / Delete (inferred from update/delete APIs + Options column) |

### Filter enums (from list JS)

- Coupon Type: `flat`, `percentage`
- Status: `1` Active · `2` Deactivated · `3` Expired

### Add Coupon drawer (opened, not submitted)

Section **Coupon Info**:

- Coupon Code* (placeholder `SUMMER25`)
- Coupon Description*
- Coupon Type* → Flat | Percentage
- After Flat selected: **Discount Amount*** (e.g. 500)
- No. of Coupons*
- Valid Up To* (dd-mm-yyyy)
- Submit: Add Coupon (not clicked)

## APIs (route map)

| Route name | URI | Role |
|---|---|---|
| `admin.coupon.list` | `coupon/coupon-list` | Hub |
| `admin.coupon.create` | `coupon/create-coupon` | POST create |
| `admin.coupon.update` | `coupon/update-coupon` | POST edit |
| `admin.coupon.delete` | `coupon/delete-coupon` | POST delete |
| `admin.coupon.status.update` | `coupon/update-status` | POST status |
| `admin.coupon.export-csv` | `coupon/export-csv` | Export (OTP gate in UI) |
| `admin.coupon.apply` | `coupon/coupon-apply` | Apply on checkout/payment |
| `admin.coupon.remove` | `coupon/coupon-remove` | Remove applied coupon |
| `admin.report.coupon` | `report/coupon-report` | Usage report |
| `admin.report.coupon-report-csv` | `report/coupon-report-csv` | Report XLS/CSV |

## Cross-component connections

```
Coupon Management (CRUD catalog)
        │
        ▼
  coupon-apply / coupon-remove  ──►  Membership / payment / invoice flow
        │                              (member + amount + discount)
        ▼
Coupon Report (redemptions)
  columns: Member Name · Coupon Code · Coupon Type · Apply Date ·
           Amount · Discount · Invoice No.
```

- **Catalog** lives under Business Setting.
- **Apply/remove** are payment-path APIs (not on the coupon list itself).
- **Report** joins coupon ↔ member ↔ invoice; UI table title incorrectly says “Referral Report” on this gym’s build (label bug); columns are coupon-usage.

## Empty / export

- List empty on this gym (no coupon rows).
- List export: CSV via OTP modal (`admin.coupon.export-csv`).
- Report: Download XLS Report + search / type / date filters.

## Catalog export OTP UX (read-only, 2026-11-27)

Shared `OtpModal` (`OtpModal-BTDabP3I.js`) used by CouponList:

1. Modal title: **Generate Report**
2. Field: **OTP\*** (text)
3. **Validate** — client compares entered value to server-provided `otp` prop; mismatch → `alert("Incorrect OTP.")`
4. On success: **Download Report** opens `route("admin.coupon.export-csv", filters)` in a new tab
5. CouponList wires `routeName: "admin.coupon.export-csv"` + current list filters into the modal

Note: this gym build mounts `OtpModal` with OTP state, but the visible export/open-trigger control was not present in the live DOM during re-check (modal infrastructure + Ziggy route remain).
