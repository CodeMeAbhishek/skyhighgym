# Feature Priority Matrix

## Scope and methodology

This priority matrix compares the observable functionality of GymOwl and our local application, and provides prioritized recommendations for a future implementation.

Priorities are based on operational necessity and data integrity:

- **P0 — Critical**: daily operations, migration data integrity, device continuity, core payments.
- **P1 — High**: standard gym operations, reporting, basic notifications.
- **P2 — Medium**: automation, operational improvements, engagement.
- **P3 — Low**: optional, secondary, or access-limited capabilities.

Statuses:

- **FULLY AVAILABLE**: accessible and completely demonstrated in the rendered UI (not a guarantee of backend perfection).
- **PARTIALLY AVAILABLE**: some screens or controls exist, but with clear functional gaps.
- **UI ONLY**: present on the screen as a label or link, with no verified backend functionality.
- **NOT AVAILABLE**: no UI or accessible evidence in the application.
- **NOT ACCESSIBLE**: gated by subscription or role; cannot be assessed.
- **NOT VERIFIED**: backend behavior cannot be verified from available access alone.

## Prioritized feature matrix

| Feature ID | Module | Feature name | GymOwl status | Our app status | Functional differences and gap summary | Recommended implementation | Priority | Complexity | Dependencies |
|---|---|---|---|---|---|---|---|---|---|
| MEM-001 | Members | Member Directory and basic listing | FULLY AVAILABLE | FULLY AVAILABLE | GymOwl exposes service-executive and occasions summaries; our app splits GP/PP and includes unmapped punch counts in its dashboard. | Unified member directory with search, filtering, and a unified plan/subscription state. | P0 | Medium | Database schema |
| MEM-002 | Members | Member Registration / Add form | FULLY AVAILABLE | PARTIALLY AVAILABLE (UI ONLY) | Local form combines personal, GP plan, and payment fields into one screen; labels Phone as “biometric PIN”. GymOwl workflow not yet seen. | Multi-step registration: (1) member profile, (2) subscription selection, (3) payment collection, (4) device mapping. **Normalize phone to E.164 and surface Client ID / Door PIN (= same 10 digits).** | P0 | High | Database, Payment, ADMS design |
| DEV-001 | Biometric / Devices | Device inventory and tracking | FULLY AVAILABLE | NOT AVAILABLE | GymOwl displays a device list with serial, type, model, and name. Our app currently exposes an unmapped punches queue without a device management screen. | Add a device registry: tenant-scoped unique serial number, model, vendor, connection state, last-seen timestamp, and sync status. | P0 | Medium | Tenant, Branch models |
| DEV-002 | Biometric / Devices | Device user mapping vs member identity | NOT AVAILABLE ON LIST SCREEN | PARTIALLY AVAILABLE (UI ONLY) | Our app couples phone to biometric PIN and exposes an unmapped punch linking tool. GymOwl mapping behavior is unobserved. | **Decouple phone from device PIN.** Create `DeviceUserMapping` preserving historic terminal user IDs without automatic renumbering. | P0 | High | Device, Member models |
| ATT-001 | Attendance | Attendance overview / ingest | FULLY AVAILABLE | PARTIALLY AVAILABLE | GymOwl renders multi-session attendance reports with dates, trainers, and sessions. Our app declares biometric-only face punches and shows mapped/unmapped check-ins. | Ingest raw punches into an append-only event ledger; derive daily attendance records; maintain an unmapped-punch review queue. | P0 | High | Device ingress, Queue |
| MBR-001 | Memberships | Package / Plan definition | FULLY AVAILABLE | PARTIALLY AVAILABLE (UI ONLY) | GymOwl has package categories (General, PT, etc.), duration, session counts, pricing, and active toggles. Our app Add form only shows a dropdown of plan names. | Configurable membership plans: category, duration, session count, price, tax rate, and active status. | P0 | Medium | Tenant model |
| PAY-001 | Payments | Payment collection and invoice tracking | FULLY AVAILABLE | PARTIALLY AVAILABLE (UI ONLY) | GymOwl tracks revenue, dues, renewals, GST, payment modes, and invoice details. Our app Add form only collects amount, remaining amount, and payment method. | Dedicated payment records, partial-payment support, pending dues tracking, and invoice/receipt generation. | P0 | High | Subscription, Member models |
| REP-001 | Reports | Sales and Revenue reporting | FULLY AVAILABLE | NOT AVAILABLE | GymOwl provides filtered sales reports with SGST, CGST, payment modes, and XLS export triggers. Our app has no sales reporting screen observed. | Sales report with date-range filters, payment-method breakdown, tax reporting, and CSV/XLSX export. | P1 | Medium | Payment records |
| REP-002 | Reports | Attendance reporting | FULLY AVAILABLE | PARTIALLY AVAILABLE | GymOwl provides multi-day attendance reports with plan, sessions, and trainer fields. Our app shows today’s check-ins and unmapped punches only. | Date-filtered attendance reports, member-wise attendance history, and absent/present summaries. | P1 | Medium | Attendance ingest |
| EMP-001 | Staff / Team | Employee and trainer management | FULLY AVAILABLE | NOT AVAILABLE | GymOwl manages employees with activities, roles, active toggles, and access control. Our app has no staff module observed. | Staff registry with roles (Admin, Trainer, Housekeeping), trainer-member assignment, and access permissions. | P1 | Medium | Auth, Tenant models |
| EMP-002 | Staff / Team | Employee attendance tracking | FULLY AVAILABLE | NOT AVAILABLE | GymOwl renders an Employee Attendance view with shift, in/out times, and total hours. Our app has no employee attendance module. | Staff check-in/out tracking, shift definition, and working-hours reporting. | P2 | Medium | Device ingress, Staff model |
| CRM-001 | CRM / Leads | Lead and follow-up management | FULLY AVAILABLE | FULLY AVAILABLE (EMPTY STATE) | GymOwl includes Enquiry and Follow Up navigation; our app has a dedicated CRM dashboard with lead counts and analytics placeholders. | Lead pipeline, source tracking, follow-up scheduling, and conversion to member. | P2 | Medium | Member model |
| DIET-001 | Workouts / Diet | Diet plan management | FULLY AVAILABLE | NOT AVAILABLE | GymOwl includes public/private diet plans with member-search assignment controls. Our app has no diet module. | Diet plan repository, custom member assignment, and PDF/printable view. | P2 | Low | Member model |
| NOTIF-001 | Communication | SMS and WhatsApp messaging | FULLY AVAILABLE (UI ONLY) | PARTIALLY AVAILABLE (UI ONLY) | GymOwl exposes SMS reports and send triggers. Our app renders a WhatsApp action and an email trigger. | Centralized notification service (WhatsApp, SMS, Email) with delivery tracking and rate-limiting. | P2 | High | External gateways |
| GRP-001 | Classes | Group class scheduling and booking | FULLY AVAILABLE (EMPTY STATE) | NOT AVAILABLE | GymOwl exposes Group Class Booking and a Booking Members list. Our app has no group classes module. | Group class calendar, trainer assignment, capacity limits, and member booking. | P2 | Medium | Trainer, Member models |
| SLOT-001 | Slots | Slot booking management | NOT ACCESSIBLE (GATED) | NOT AVAILABLE | GymOwl requires a separate subscription; our app has no slot management. | Optional future enhancement for hourly gym-floor capacity booking. | P3 | High | Member, Capacity models |
