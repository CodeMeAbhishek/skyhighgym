# Screen 55 — Tax Invoice: GymOWl A4 face + one-page print

| Field | Value |
|-------|-------|
| GymOWl | Client's printed A4 scan of `SHGF/2026-27/189` (Subin R S) |
| SHG | `/members/<pk>/payment/<payment_pk>/invoice/` (+ email / WhatsApp PDF, payment panel) |
| Done | 2026-12-05 |
| Commits | `c84f830` → `a1dfe38` → `f8a3c3c` (all deployed) |
| Supersedes | Face/CSS parts of `33_invoice_face_shell.md` |

## Goal

Copy the GymOWl invoice exactly (layout, type sizes, spacing), and always print on **one A4 sheet**,
with the *Authorized by / Member signature* line present.

## Layout spec (measured off the scan, 4.31 px/mm)

| Element | Size (px @ k=1) | Position (mm from sheet top / left) |
|---------|-----------------|-------------------------------------|
| Page margins (`@page` = screen padding) | — | 8 top · 6 sides · 11 bottom |
| Logo | 15.9 mm tall | art 12.1–24.1, x 11.1 |
| "Tax Invoice" | 17.9 bold | cap 10.2, centred |
| Bill No / Invoice Date | 13.5 | 14.4 / 20.2, right inset 5.1 |
| Rule 1 | 1.5 px | 29.1 |
| BILL FROM / BILL TO | 14.8 bold | 33.9; Bill To at x 109.5 (52.3 %) |
| Details labels / values | 12.75 / 13 (name, client, mobile bold) | rows 41.3 → 81.9; values x 36.9 |
| Comment | 13.25 (value bold) | 89.6, x 9.3 |
| Plan table | header 12 bold on `#3e3e3e`, body 13, centred, 1 px `#8c8c8c` borders | 94.0 → 111.6 |
| Totals | labels 13.3, values 14 bold | rows 116.3 / 122.5 / 128.6; middle col x 83.3 |
| "Payment log" | 14.5 Times bold | 138.3, centred |
| Payment log table | 11.5 | 143.9 → 161.7 |
| Rule 2 | 1.5 px | 165.8 |
| Terms title / RULES line / points | 14.4 bold / 12 / 10.8 (line 14.6) | 169.2 / 175.2 / 179.8…; x 12.1, hanging indent 4.4 mm |
| Authorized by / gym name | 16 / 14.5 bold, gap 3.7 mm | 280.3 |
| Member signature + line | 13.5; line **40 mm** (client asked for more than GymOWl's 24 mm) | right edge 203.7 |

Every element verified within ~1 mm and 96–104 % of the reference width
(overlay diff of Chrome PDF vs scan).

## One-page mechanism

- All sizes are `calc(Npx * var(--inv-k))` (type) and `calc(Npx * var(--inv-s))` (spacing) in `static/shg_invoice.css`.
- Fit script in `invoice.html`: if content is taller than the sheet × `SAFE` (0.997) it shrinks `k = s` (floor `K_MIN` 0.5);
  if shorter it grows spacing `s` (max 3). Runs on load, `fonts.ready`, `beforeprint`, Print button.
- **Chrome fires `beforeprint` while laying out the print** — the sheet then has no padding, so the script
  pins the measure width to sheet width minus the `@page` side margins (`pageMarginXMm()`); measuring at
  210 mm under-counted wraps and pushed the sign-off to a second page.
- Print sheet is a `min-height` (277 mm), never fixed height + `overflow:hidden` (that clipped the sign-off).
- Sign-off follows Terms with a 24 px gap; spare height stays below it.

| Payment-log rows | Type scale | Pages |
|------------------|-----------|-------|
| 1 | 100 % | 1 |
| 3 | 96 % | 1 |
| 4 | 93 % | 1 |
| 12 | 76 % | 1 |
| 25 | 59 % | 1 |

Multiple log rows come from split payment modes (one row per mode); each invoice lists only its own payment.

**Print settings:** A4 · Margins Default · Scale Default (100 %) · Headers/footers off.
Letter paper or scale > 100 % can still spill. Sign-off sits at ~284 mm like GymOWl's print; an earlier
SHG version was cut on the gym printer at ~285 mm, so **one physical test print is pending**.

## Comment line

- Prints `PaymentHistory.notes` as `Comment: <b>…</b>` above the plan table (GymOWl position).
- Import / reconcile audit lines are never printed: lines starting `[delta-import]`, `[import]`,
  `[gymowl-dues-reconcile …]` (they named another member's phone).
- **Print comment** checkbox on the invoice screen (only when a comment exists), ticked by default.
  Unticking hides it on screen/print and sends `comment=0` with the email link, WhatsApp form and
  balance-toggle links (`_invoice_show_comment`, `_apply_invoice_comment_choice` in `members/views.py`).
- Open: GymOWl-imported sale-detail notes (`GymOWl import export:sales / Sale type … Closed by …`)
  still print unless unticked — owner to decide whether to auto-hide.

## Email / WhatsApp PDF (xhtml2pdf)

- `invoice_email.html` styles rewritten without CSS `var()` / `calc()` — xhtml2pdf 0.2.11 raised
  `Invalid color value var(--inv-line)` and no PDF was produced.
- `invoice_html_to_pdf()` (`members/utils/invoice_pdf.py`) sanitizes text for Helvetica: `₹` → `Rs.`.
- Fixed scale (no fit script); fits one page with a 16-point terms block.

## Tests

`members/tests/test_invoice_printing.py`: Selected Plans Total, numbered terms rows, comment position,
audit-line filter, comment checkbox (screen + email/WhatsApp choice), email/WhatsApp PDF builds on one page.

## Data differences vs GymOWl (not layout)

Mobile prints `+91…`; amounts use a comma (`₹3,000.00`); Plan Amount / Discount follow SHG's tax math;
Sessions `—` when the package has none; GymOWl does not align its own Surcharge / Balance values (±2 mm).
