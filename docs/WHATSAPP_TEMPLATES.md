# WhatsApp message templates (Skyhigh Gym & Fitness)

Create **3 separate Utility templates** (one per reminder stage) plus birthday.

Do **not** use em dashes (—) in any template body. Use a hyphen (-) or a new line instead.

All reminder templates use the same variables:

| Var | Meaning |
|-----|---------|
| `{{1}}` | Member name |
| `{{2}}` | Gym name |
| `{{3}}` | Branch (e.g. Sama) |
| `{{4}}` | End date only (`14 Dec 2026`) |

---

## 1) `membership_reminder_30` (Utility, Default, English)

**When:** 30 days before expiry

```text
Hello {{1}} 💪

Your membership at {{2}} ({{3}} branch) expires in 30 days on {{4}}.

Stay consistent - a few strong sessions now keep your progress moving 🏋️
Please renew or visit us if you have any questions.
If you already renewed, please ignore this message.

{{2}} Team
```

Samples: Rahul / Skyhigh Gym & Fitness / Sama / 14 Dec 2026

---

## 2) `membership_reminder_15` (Utility, Default, English)

**When:** 15 days before expiry (also used for manual WhatsApp button if not on an exact stage day)

```text
Hello {{1}} 💪

Friendly reminder from {{2}} ({{3}} branch): your membership expires in 15 days on {{4}}.

Keep the momentum going 🏋️ - renew soon so your training stays uninterrupted.
If you already renewed, please ignore this message.

{{2}} Team
```

---

## 3) `membership_reminder_0` (Utility, Default, English)

**When:** expiry day

```text
Hello {{1}} 💪

Your membership at {{2}} ({{3}} branch) expires today ({{4}}).

Renew today and keep your fitness streak alive 🔥
Visit us or renew now so you don't lose access.
If you already renewed, please ignore this message.

{{2}} Team
```

---

## 4) `birthday_wish` (Marketing, English)

```text
Happy Birthday {{1}}! 🎉🎂

The {{2}} team ({{3}} branch) wishes you strength, energy, and a fantastic year ahead 💪
See you at the gym!
```

---

## Invoice PDF templates (DOCUMENT header)

Create **2 Utility** templates with a **Document** header (sample PDF upload required in Meta).
Desk auto-picks welcome vs renewal: first non-refund payment = welcome; later payments = renewal.

| Var | Meaning |
|-----|---------|
| `{{1}}` | Member name |
| `{{2}}` | Gym name |
| `{{3}}` | Branch (e.g. Sama) |
| `{{4}}` | Bill / invoice number |
| `{{5}}` | Amount (e.g. `Rs 8,000`) |
| `{{6}}` | Period (e.g. `01/01/26 to 01/04/26 (3 Months)`) |

**Header:** Media type = Document (PDF). Filename can be set at send time.

Do **not** use em dashes. Samples: Rahul / Skyhigh Gym & Fitness / Sama / 042 / Rs 8,000 / 01/01/26 to 01/04/26 (3 Months)

**Important:** Meta does **not** allow the same variable twice (e.g. do not reuse `{{2}}` or `{{3}}`). Each `{{n}}` may appear only once in the body.

Header must be **Document** and you must upload a **sample PDF** under Media sample (cannot be None).

### 5) `invoice_welcome` (Utility, Default, English)

**When:** first join / first payment invoice

```text
Welcome to the {{2}} family, {{1}}! 💪🎉

We are genuinely happy you chose our {{3}} branch to begin your fitness journey. This is more than a membership - it is a personal commitment to becoming stronger, healthier, and more confident every week.

Our coaches are here to guide you, cheer you on, and help you build habits that last. Walk in with pride - this is your space now.

Please find your invoice attached as a PDF for your records.

Bill No: {{4}}
Amount: {{5}}
Membership: {{6}}

See you on the floor soon. Let's make every session count.
With warm regards,
The Team
```

### 6) `invoice_renewal` (Utility, Default, English)

**When:** renewal payment invoice

```text
Great to have you back with us, {{1}}! 🔥💪

Thank you for renewing at {{2}} ({{3}} branch). Your consistency already sets you apart - renewing means you are choosing progress again, and we truly appreciate that trust.

The next chapter of your training starts now. Push a little harder, stay curious, and keep showing up for yourself. We will be right beside you.

Please find your invoice attached as a PDF for your records.

Bill No: {{4}}
Amount: {{5}}
Membership: {{6}}

Let's keep the momentum alive. Stronger days are ahead.
With warm regards,
The Team
```

---

## `.env`

```env
WHATSAPP_TEMPLATE_REMINDER_30=membership_reminder_30
WHATSAPP_TEMPLATE_REMINDER_15=membership_reminder_15
WHATSAPP_TEMPLATE_REMINDER_0=membership_reminder_0
WHATSAPP_TEMPLATE_BIRTHDAY=birthday_wish
WHATSAPP_TEMPLATE_INVOICE_WELCOME=invoice_welcome
WHATSAPP_TEMPLATE_INVOICE_RENEWAL=invoice_renewal
WHATSAPP_TEMPLATE_LANG=en
```

If Meta uses English (US), set `WHATSAPP_TEMPLATE_LANG=en_US`.

## Test phase vs live

| `.env` | Opening desk | Manual buttons (invoice / reminder / birthday) |
|--------|--------------|--------------------------------------------------|
| `WHATSAPP_AUTO_DAILY=False` (test) | **No** auto expiry/birthday blast | Still work — use these to test |
| `WHATSAPP_AUTO_DAILY=True` (live) | Auto once/day + hourly catch-up | Still work |
| `WHATSAPP_TEST_PHONES=98…` (optional) | Auto only to listed mobiles | Unrestricted |

When templates are approved and you are ready for the gym: set `WHATSAPP_AUTO_DAILY=True`.

## Desk daily job (packed in EXE)

No Windows Task Scheduler needed. When `WHATSAPP_AUTO_DAILY=True` and the desk EXE (or `run_app.py`) starts:

1. Sends **expiry reminders** for **Gym (GP) and PP** with catch-up windows:
   - **30-day** template if 16–30 days left (covers missing the exact day-30)
   - **15-day** template if 1–15 days left
   - **0-day** template if 0 to 2 days past expiry (expiry day + short grace)
2. Sends **birthday** wishes for members with DOB today
3. Re-checks about every hour while the app stays open (once per calendar day max)

Each stage is sent **once** per membership (logged). Opening late still catches up inside the window.

Open the gym software regularly (PC online + WhatsApp credentials in `.env`).

Manual override (dev / support):

```bash
python manage.py send_whatsapp_expiry_reminders
python manage.py send_whatsapp_expiry_reminders --force
```

## Invoice WhatsApp

- After **Add Member** or **Renew**, the invoice page opens and offers a **WhatsApp** send popup (when phone + API are ready).
- You can also send anytime from the invoice page: **WhatsApp Welcome** or **WhatsApp Renewal**.
