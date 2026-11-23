# GymOwl — Application Sitemap (Observed Scope)

## Audit boundary

This sitemap is based on navigation and page-state observations from the authorized GymOwl Comet session. It is not a source-code route map. Routes were only opened through the application’s own visible navigation or links already observed in its UI. Query values containing account/context identifiers are omitted below.

| ID | Module / navigation label | Observed path | Status | Evidence / notes |
|---|---|---|---|---|
| GOW-NAV-001 | Dashboard | `/dashboard` | VISITED | EV-REA-001. Dashboard contained follow-up and summary UI. |
| GOW-NAV-002 | Enquiry | `/enquiry/list?enq_type=0` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-003 | Follow Up | `/follow-up/list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-004 | Members | `/members/list?member_type=all` | VISITED | EV-REA-002; member summary cards, filters, list, XLS, SMS/notification controls. |
| GOW-NAV-005 | Membership Packages | `/membership-plan/list?plan_type=1` | VISITED | EV-REA-003; plan categories, duration/sessions/price/activation controls. |
| GOW-NAV-006 | Memberships | `/membership/list?plan_type_id=1` | VISITED | Membership list rendered with dates, sessions, trainer, add-on days and status. |
| GOW-NAV-007 | Members Workout Card | `/workout/public-list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-008 | Membership Analytics | `/membership-anlytics/list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-009 | Feedback Management | `/feedback/list` | VISITED | Empty-state screen observed; detailed actions not visible. |
| GOW-NAV-010 | Balance Due Reports | `/report/balance-due-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-011 | Sales Reports | `/report/sales-reports` | VISITED | Sales/collections summary, filters, XLS trigger, wide report table. |
| GOW-NAV-012 | Expired Member Report | `/report/expired-member-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-013 | Members Report Card | `/report/member-report-card` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-014 | Due Membership Report | `/report/due-membership-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-015 | SMS Report | `/report/sms-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-016 | Attendance Report | `/report/sevenday-attendance-report` | VISITED | Attendance count, present/absent/live links, filters, XLS, session/trainer/date fields. |
| GOW-NAV-017 | PT Report | `/report/pt-sales-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-018 | Referral Reports | `/report/referral-list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-019 | Coupon Report | `/report/coupon-report` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-020 | DietPlan Management | `/diet/public-list` | VISITED | Public/private switch, create trigger, plan cards, member-search controls. |
| GOW-NAV-021 | Employees | `/employees/list` | VISITED | Employee list, activity/role, activation, access control link. |
| GOW-NAV-022 | Employee Attendance | `/employees/employee-attendance` | VISITED | Attendance table columns visible; no data rows in observed capture. |
| GOW-NAV-023 | Payments | `/payment/list?payment_type=all` | VISITED | Revenue/payment-type summaries, date filters, payment list. |
| GOW-NAV-024 | Expense Management | `/expenses/list` | VISITED | Expense total, staff/date filter, XLS trigger, edit/delete controls. |
| GOW-NAV-025 | WhatsApp Web | `/whatsapp` | DISCOVERED | Link observed; not opened to avoid accidental message/session behavior. |
| GOW-NAV-026 | Slot Management | `/slots/list` | VISITED — NOT ACCESSIBLE | Page shows subscription-access limitation: contact GymOwl team for Slot Booking subscription. |
| GOW-NAV-027 | Coupon Management | `/coupon/coupon-list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-028 | Trial Management | `/trial/list` | DISCOVERED | Link observed; not yet opened. |
| GOW-NAV-029 | Group Classes | `/group-classes/list` | VISITED | Group Class Booking, booking-members link, create trigger, empty state. |
| GOW-NAV-030 | Biometric | `/biometric/list` | VISITED | EV-REA-004; device list with serial/type/model/name. |
| GOW-NAV-031 | Gym Details | `/gym/details` | VISITED | Read-only business-details view; Edit link not invoked. |
| GOW-NAV-032 | Business Setting | sidebar group | DISCOVERED | Group label seen but its nested route inventory not yet determined. |
| GOW-NAV-033 | Setting | sidebar group | DISCOVERED | Group label seen; Biometric and Gym Details child pages observed. |

## Accessibility and state notes

- The examined GymOwl account exposed multiple operational modules and report categories, but accessible navigation does not prove complete functionality or backend workflow behavior.
- All observations are role-dependent. The current role was not identified from a permissions page.
- Mutation-capable controls (Add, Edit, Delete, activation toggles, messaging, exports, device actions, booking and payment controls) were deliberately not invoked.
- “Generate XLS Report” controls were observed on Members, Memberships, Expenses, Attendance Reports, and Sales Reports; actual export behavior and file contents remain UNKNOWN because exports were not triggered.
