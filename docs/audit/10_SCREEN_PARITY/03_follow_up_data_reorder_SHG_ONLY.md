# Screen 03 — Follow Up data / sequence — SHG ONLY

| Field | Value |
|---|---|
| Path | `http://127.0.0.1:8000/crm/follow-ups/` |
| Explored | 2026-11-28 (evening re-compare) |
| Evidence | Live browser + `build_followup_rows` / `crm/views.follow_up_queue` |

## Default load (no date)

- **Total Follow Ups (647)** · **Page 1 of 130** @ 5/page
- **Page 1** (observed): all **MISSED · Expired Membership · System**
  - 29 Oct, 2026 Neel Shah, Rangam Modi, Sharad Shrivastava, Vrushang Shah
  - 31 Oct, 2026 Abhishek Suthar
- Builder breakdown (same user, no date):  
  - Enquiry PENDING **500**  
  - Expired Membership MISSED **74**  
  - Membership Renewal PENDING **70**  
  - Birthday PENDING **3**  
- Sort key in code: `_business_sort_key` → heat ↑ · **due ASC** · kind (expired→birthday→renewal→crm) · name → **oldest due first**

## Date filter today (`?date=2026-11-28`)

- **Total Follow Ups (73)** · Page 1 of 15
- Page 1: Birthday ×3 (Bhavesh Tholia, Manil Patel, Pranav Patel) + Membership Renewal (Sunil Raval, jaivin Palas, …)
- Builder: Birthday PENDING **3** · Membership Renewal PENDING **70** · **no** Expired-today row for Sunil (shown as Renewal)

## Chrome vs data note

- Filters / columns / XLS / more_vert verbs already match prior chrome parity (`03_follow_up.md`)
- Synthetic rows: Allocate **—** · Scheduled By **System**
- Date control is a **single** `date` input (not GymOWl start/end range UI)

## Row menu

Edit Response · History · Done (present on rows)
