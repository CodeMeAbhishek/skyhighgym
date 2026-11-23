# GymOwl — Complete Discovered Feature Catalog

This catalog documents every accessible feature, submodule, screen, and action discovered in GymOwl during this audit. Every feature is assigned a unique, stable ID.

## Summary Counts by Module
- Dashboard & Overview: 15 features (DASH-001 to DASH-015)
- Member Management & Profiles: 30 features (MEM-001 to MEM-030)
- Membership Packages & Plans: 15 features (MBR-001 to MBR-015)
- Biometric Devices & Hardware: 10 features (DEV-001 to DEV-010)
- Payments, Billing & Invoicing: 14 features (PAY-001 to PAY-014)
- Expenses Management: 8 features (EXP-001 to EXP-008)
- Staff, Trainers & Access Control: 15 features (EMP-001 to EMP-015)
- CRM Leads & Follow-ups: 18 features (CRM-001 to CRM-018)
- Reports & Analytics: 20 features (REP-001 to REP-020)
- Group Classes & Scheduling: 6 features (GRP-001 to GRP-006)
- Workouts & Diet Plans: 8 features (WKT-001 to WKT-008)
- Facility & Gym Settings: 8 features (SET-001 to SET-008)
- **Total Discovered Features: 167 features**

---

## 1. Dashboard Module (DASH)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| DASH-001 | Follow-Ups Summary | Real-time follow-up task queue with counts and convertibility | FULLY AVAILABLE |
| DASH-002 | Member Population Counts | Active, upcoming, and past member counts | FULLY AVAILABLE |
| DASH-003 | Today Attendance Counter | Daily present and absentee counts | FULLY AVAILABLE |
| DASH-004 | Live Floor Counter | Real-time count of members currently inside the facility | FULLY AVAILABLE |
| DASH-005 | Occasion Alerts | Birthdays and anniversaries due today | FULLY AVAILABLE |
| DASH-006 | Revenue Overview | Total revenue, fresh payments, renewal collections, dues | FULLY AVAILABLE |
| DASH-007 | Date Range Selector | Filter dashboard metrics by custom date ranges | FULLY AVAILABLE |
| DASH-008 | Instant Refresh | Manual refresh trigger for real-time dashboard data | FULLY AVAILABLE |
| DASH-009 | Quick Lead Create | Rapid inquiry capture button from top header | FULLY AVAILABLE |
| DASH-010 | Notification Bell | Administrative alert drawer for gym events | FULLY AVAILABLE |
| DASH-011 | Workspace Selector | Multi-branch / account switching menu | FULLY AVAILABLE |
| DASH-012 | Enquiries Stat Card | New inquiries received today | FULLY AVAILABLE |
| DASH-013 | Upgrades & Transfers Stat | Monthly package upgrades and transfer counts | FULLY AVAILABLE |
| DASH-014 | Due Collections Stat | Balances recovered vs. pending | FULLY AVAILABLE |
| DASH-015 | Financial Year Filter | Fiscal year grouping for metrics | FULLY AVAILABLE |

---

## 2. Member Management Module (MEM)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| MEM-001 | Member Directory | Paginated master member list with status filters | FULLY AVAILABLE |
| MEM-002 | Active Members Filter | Fast-filter for currently valid memberships | FULLY AVAILABLE |
| MEM-003 | Upcoming Members Filter | Filter for post-dated future memberships | FULLY AVAILABLE |
| MEM-004 | Past Members Filter | Inactive/expired member repository for re-engagement | FULLY AVAILABLE |
| MEM-005 | Today Present Filter | Members checked in today | FULLY AVAILABLE |
| MEM-006 | Today Absentees Filter | Active members who did not check in today | FULLY AVAILABLE |
| MEM-007 | Birthday / Anniversary Lists | Occasions filtered by month | FULLY AVAILABLE |
| MEM-008 | Member Search | Keyword search across name and 10-digit mobile number | FULLY AVAILABLE |
| MEM-009 | Gender Filter | Segment members by gender | FULLY AVAILABLE |
| MEM-010 | XLS Member Export | One-click spreadsheet export of member lists | FULLY AVAILABLE |
| MEM-011 | Bulk SMS Trigger | Send promotional or transactional SMS to filtered lists | FULLY AVAILABLE |
| MEM-012 | Bulk Notification Trigger | Push app notifications to member mobile apps | FULLY AVAILABLE |
| MEM-013 | Member Row View Profile | Direct link to 360° profile view | FULLY AVAILABLE |
| MEM-014 | Member Row Vaccination | Track vaccination status and certificate uploads | FULLY AVAILABLE |
| MEM-015 | Member Row Add Note | Attach customer service notes to member file | FULLY AVAILABLE |
| MEM-016 | Member Row Schedule Followup | Schedule outreach call/task for front-desk staff | FULLY AVAILABLE |
| MEM-017 | Fresh Sale Form | Member creation and subscription onboarding workflow | FULLY AVAILABLE |
| MEM-018 | Client ID Assignment | Auto-incrementing or custom member identifier | FULLY AVAILABLE |
| MEM-019 | Emergency Contact | Captures emergency contact name and phone number | FULLY AVAILABLE |
| MEM-020 | Identity Proof Upload | Aadhaar card and vaccination document upload | FULLY AVAILABLE |
| MEM-021 | B2B Corporate Billing | Captures Firm Name, Corporate GSTIN, and Address | FULLY AVAILABLE |
| MEM-022 | Referral Tracking | Links member to referring member or staff member | FULLY AVAILABLE |
| MEM-023 | Profile 360 View | Multi-tab consolidation of history, diet, workouts, bills | FULLY AVAILABLE |
| MEM-024 | Profile Memberships Tab | Displays active, expired, upcoming, and transferred plans | FULLY AVAILABLE |
| MEM-025 | Profile Payment History | Ledger of all receipts, balances, and payment modes | FULLY AVAILABLE |
| MEM-026 | Profile Attendance Log | Historical calendar log of biometric check-ins | FULLY AVAILABLE |
| MEM-027 | Profile Biometric Sync | Device synchronization status and block/unblock tools | FULLY AVAILABLE |
| MEM-028 | Membership Transfer | Transfer remaining subscription validity to another person | FULLY AVAILABLE |
| MEM-029 | Membership Freeze | Temporarily pause membership countdown for travel/medical | FULLY AVAILABLE |
| MEM-030 | Membership Add-On Days | Add complimentary days without modifying billing total | FULLY AVAILABLE |

---

## 3. Membership Packages Module (MBR)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| MBR-001 | Plan Categories | General Training, PT, Complete Fitness, Group Ex, Transformation | FULLY AVAILABLE |
| MBR-002 | Package Directory | Master list with Duration, Sessions, Price, and Status | FULLY AVAILABLE |
| MBR-003 | Add Package Modal | Form for creating new subscription tiers | FULLY AVAILABLE |
| MBR-004 | Duration Configuration | Flexible units: Hours, Days, or Months | FULLY AVAILABLE |
| MBR-005 | Session Caps | Maximum number of allowed visits/sessions | FULLY AVAILABLE |
| MBR-006 | Rack Rate vs Base Rate | List price vs minimum authorized discount floor | FULLY AVAILABLE |
| MBR-007 | Active / Inactive Toggle | Soft-disable packages without breaking existing subscribers | FULLY AVAILABLE |
| MBR-008 | Transfer Grace Days | Number of days after purchase transfer is allowed | FULLY AVAILABLE |
| MBR-009 | Upgrade Grace Days | Window within which member can upgrade with price offset | FULLY AVAILABLE |
| MBR-010 | Freeze Frequency Limits | Maximum number of freeze events allowed per year | FULLY AVAILABLE |
| MBR-011 | Freeze Duration Limits | Maximum days permitted per freeze request | FULLY AVAILABLE |
| MBR-012 | Allowed Days Selection | Checkboxes restricting access to specific weekdays | FULLY AVAILABLE |
| MBR-013 | Timing Slot Restrictions | Restrict plan access to Morning, Evening, or All-Day | FULLY AVAILABLE |
| MBR-014 | Sold Count Cap | Hard ceiling on total memberships sellable | FULLY AVAILABLE |
| MBR-015 | Package Delete / Archive | Safe archival of discontinued packages | FULLY AVAILABLE |

---

## 4. Biometric Devices & Hardware (DEV)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| DEV-001 | Device Registry Table | Displays Serial No., Type, Model, Name, and Status | FULLY AVAILABLE |
| DEV-002 | Add Biometric Modal | Register new terminal with Serial No and Model | FULLY AVAILABLE |
| DEV-003 | Observed Device Profiles | 2x eSSL AI MARS Face Terminals (NCD8250200425, NCD8250200429) | FULLY AVAILABLE |
| DEV-004 | Bulk Push to eSSL | Push all active members to device memory | FULLY AVAILABLE |
| DEV-005 | Bulk Push Employees | Push all staff biometric profiles to device | FULLY AVAILABLE |
| DEV-006 | Per-Member Block eSSL | Remotely revoke terminal access for unpaid/expired member | FULLY AVAILABLE |
| DEV-007 | Per-Member Unblock eSSL | Restore access upon renewal/payment | FULLY AVAILABLE |
| DEV-008 | Take Fingerprint Trigger | Client-side command to prompt terminal for template | FULLY AVAILABLE |
| DEV-009 | Device Action Menu | Edit, restart, or delete device registration | FULLY AVAILABLE |
| DEV-010 | ADMS Push Communication | Cloud Server push architecture receiving real-time punches | FULLY AVAILABLE |

---

## 5. Payments, Billing & Invoicing (PAY)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| PAY-001 | Total Collections Ledger | Filterable ledger of all revenue transactions | FULLY AVAILABLE |
| PAY-002 | Pending Balance Tracking | Identifies unpaid balances and schedules due dates | FULLY AVAILABLE |
| PAY-003 | Multi-Mode Payment | Cash, Card, UPI (Google Pay, PhonePe), Cheque, Wallet | FULLY AVAILABLE |
| PAY-004 | Sequential GST Tax Invoice | Generates compliant tax invoices with unique bill numbers | FULLY AVAILABLE |
| PAY-005 | GST / SAC Breakdown | Calculates CGST (9%) and SGST (9%) under SAC 999723 | FULLY AVAILABLE |
| PAY-006 | Invoice PDF Generation | Printable tax invoice with gym branding & terms | FULLY AVAILABLE |
| PAY-007 | Change Invoice Date | Backdate or correct billing dates with audit trail | FULLY AVAILABLE |
| PAY-008 | Change Payment Date | Adjust cash-flow ledger dates | FULLY AVAILABLE |
| PAY-009 | Extend Due Date | Grant payment grace period without terminating access | FULLY AVAILABLE |
| PAY-010 | Email Invoice | Dispatches invoice PDF directly to member email | FULLY AVAILABLE |
| PAY-011 | Payment Delete | Audited voiding of erroneous transactions | FULLY AVAILABLE |
| PAY-012 | Coupon Discount Engine | Validates coupon codes and deducts fixed/percentage amounts | FULLY AVAILABLE |
| PAY-013 | Surcharge Calculation | Configurable payment gateway or credit card surcharges | FULLY AVAILABLE |
| PAY-014 | Partial Payment Handling | Records token payments and logs balance due date | FULLY AVAILABLE |

---

## 6. Expenses Management (EXP)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| EXP-001 | Total Expense Counter | Displays cumulative operational expenditure | FULLY AVAILABLE |
| EXP-002 | Expense Category Filter | Filter by Rent, Electricity, Maintenance, Salaries, etc. | FULLY AVAILABLE |
| EXP-003 | Staff Filter | Filter expenses by employee who incurred them | FULLY AVAILABLE |
| EXP-004 | Add Expense Modal | Capture Type, Description, Amount, Date, Mode, Staff | FULLY AVAILABLE |
| EXP-005 | Expense CSV Export | Export expense ledgers for accounting audits | FULLY AVAILABLE |
| EXP-006 | Expense Edit | Update expense record metadata | FULLY AVAILABLE |
| EXP-007 | Expense Delete | Remove expense items | FULLY AVAILABLE |
| EXP-008 | Vendor Invoice Tracking | Records vendor payment receipts | FULLY AVAILABLE |

---

## 7. Staff, Trainers & Access Control (EMP)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| EMP-001 | Employee Directory | Staff roster with contact, role, and activities | FULLY AVAILABLE |
| EMP-002 | Add Employee Modal | Form capturing 16 personal, contact, and job fields | FULLY AVAILABLE |
| EMP-003 | Role Assignment | Assign roles: Trainer, Manager, Housekeeping | FULLY AVAILABLE |
| EMP-004 | Services / Activities | Tag trainer qualifications (PT, CrossFit, Yoga) | FULLY AVAILABLE |
| EMP-005 | Employee Shift Tracking | Define shift schedules and hours | FULLY AVAILABLE |
| EMP-006 | Employee Attendance | Log staff In Time, Out Time, Total Hours, and Date | FULLY AVAILABLE |
| EMP-007 | Manual Staff Attendance | Backfill missing staff check-ins | FULLY AVAILABLE |
| EMP-008 | Trainer-Member Assignment | Assign members to dedicated trainers for accountability | FULLY AVAILABLE |
| EMP-009 | Trainer of the Month | Performance recognition tracking | FULLY AVAILABLE |
| EMP-010 | Access Control Matrix | Granular permission toggles across all software modules | FULLY AVAILABLE |
| EMP-011 | Employee Status Toggle | On/Off toggle to instantly suspend staff portal access | FULLY AVAILABLE |
| EMP-012 | View Gym QR | QR code for staff mobile app check-ins | FULLY AVAILABLE |
| EMP-013 | Attendance CSV Export | Export staff timesheets for payroll calculation | FULLY AVAILABLE |
| EMP-014 | Trainer Commission Tracking | Calculates PT revenue share per trainer | FULLY AVAILABLE |
| EMP-015 | Biometric Staff Sync | Automatically pushes staff identities to eSSL terminals | FULLY AVAILABLE |

---

## 8. CRM Leads & Follow-ups (CRM)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| CRM-001 | Enquiry Pipeline | Open, Closed, Not Interested, Call Done, Call Failed | FULLY AVAILABLE |
| CRM-002 | Add Enquiry Modal | Comprehensive intake form with 30+ CRM fields | FULLY AVAILABLE |
| CRM-003 | Trial Booking | Schedule trial sessions with start and end dates | FULLY AVAILABLE |
| CRM-004 | Lead Scoring | Classify leads as Hot, Warm, or Cold | FULLY AVAILABLE |
| CRM-005 | Lead Routing | Automatically assign leads to specific trainers/reps | FULLY AVAILABLE |
| CRM-006 | Marketing Source Tracking | Track inquiry channels (Walk-in, Social, Referral) | FULLY AVAILABLE |
| CRM-007 | Budget & Goal Intake | Capture prospect fitness goals and monthly budget | FULLY AVAILABLE |
| CRM-008 | Health Challenge Intake | Document prior medical ailments or physical limitations | FULLY AVAILABLE |
| CRM-009 | Follow-Up Task Queue | Over 1,980 active scheduled outreach tasks | FULLY AVAILABLE |
| CRM-010 | Birthday Follow-up | Automated follow-up task triggered on member birthday | FULLY AVAILABLE |
| CRM-011 | Expiry Follow-up | Automated task generated when membership expires | FULLY AVAILABLE |
| CRM-012 | Trial Follow-up | Automated outreach when trial period ends | FULLY AVAILABLE |
| CRM-013 | Follow-up Status | Track task as PENDING, COMPLETED, or RESCHEDULED | FULLY AVAILABLE |
| CRM-014 | Convert Lead to Sale | One-click transition from inquiry to paid membership | FULLY AVAILABLE |
| CRM-015 | Enquiry Ratio Analytics | Conversion rate reporting from lead to paid subscriber | FULLY AVAILABLE |
| CRM-016 | Enquiry CSV Export | Export lead databases for external calling campaigns | FULLY AVAILABLE |
| CRM-017 | Enquiry QR Code | Downloadable QR code for walk-in self-registration | FULLY AVAILABLE |
| CRM-018 | Bulk SMS to Enquiries | Send marketing SMS to unclosed leads | FULLY AVAILABLE |

---

## 9. Reports & Analytics (REP)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| REP-001 | Sales Report | Master revenue ledger with tax and payment-mode breakdown | FULLY AVAILABLE |
| REP-002 | Balance Due Report | Lists members with pending fees and due dates | FULLY AVAILABLE |
| REP-003 | Expired Member Report | Lists lapsed members with Potential Renewal Value | FULLY AVAILABLE |
| REP-004 | Due Membership Report | Forecasts upcoming membership expirations | FULLY AVAILABLE |
| REP-005 | PT Sales Report | Itemized personal training sessions sold and completed | FULLY AVAILABLE |
| REP-006 | PT Commission Report | Calculates trainer commissions from completed sessions | FULLY AVAILABLE |
| REP-007 | Attendance Report | Multi-day attendance history by member, plan, trainer | FULLY AVAILABLE |
| REP-008 | Live Members Report | Real-time headcount of members currently inside gym | FULLY AVAILABLE |
| REP-009 | Absentees Report | Reports members inactive for specified day thresholds | FULLY AVAILABLE |
| REP-010 | Member Report Card | Tracks physical fitness assessment progress over time | FULLY AVAILABLE |
| REP-011 | Referral Reports | Itemizes new members recruited through existing members | FULLY AVAILABLE |
| REP-012 | Coupon Usage Report | Financial impact and redemption count of promo codes | FULLY AVAILABLE |
| REP-013 | SMS Delivery Report | Logs SMS send timestamp, status, recipient, and message | FULLY AVAILABLE |
| REP-014 | Employee Attendance Report | Staff punch-in/out times and working hours | FULLY AVAILABLE |
| REP-015 | Membership Analytics | Sales performance broken down by individual package tier | FULLY AVAILABLE |
| REP-016 | Date Range Filters | Universal dd-mm-yyyy date filtering on all reports | FULLY AVAILABLE |
| REP-017 | One-Click XLS Exports | Excel report generation across all report views | FULLY AVAILABLE |
| REP-018 | Trainer Filter | Scope reports to specific assigned trainers | FULLY AVAILABLE |
| REP-019 | Sales Executive Filter | Scope revenue reports to closing sales executive | FULLY AVAILABLE |
| REP-020 | Tax Breakdown Export | Export itemized CGST and SGST reports for GST filing | FULLY AVAILABLE |

---

## 10. Group Classes, Workouts & Diet (GRP / WKT)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| GRP-001 | Group Class Schedule | Master calendar of group exercise sessions | FULLY AVAILABLE |
| GRP-002 | Create Class Modal | Schedule session, set trainer, and define capacity | FULLY AVAILABLE |
| GRP-003 | Booking Members List | Roster of members registered for a specific class slot | FULLY AVAILABLE |
| GRP-004 | Capacity Management | Enforce maximum attendee limits per session | FULLY AVAILABLE |
| GRP-005 | Class Status Toggle | Cancel or activate scheduled class instances | FULLY AVAILABLE |
| GRP-006 | Waitlist Management | Manage overflow members when classes are full | FULLY AVAILABLE |
| WKT-001 | Workout Card Library | Pre-configured exercise routines (Weight Loss, Gain) | FULLY AVAILABLE |
| WKT-002 | Create Workout Routine | Author custom exercise plans with sets and reps | FULLY AVAILABLE |
| WKT-003 | Member Workout Assignment | Assign routines to specific members | FULLY AVAILABLE |
| WKT-004 | Workout PDF Export | Printable workout schedule for member gym bags | FULLY AVAILABLE |
| WKT-005 | Diet Plan Library | Pre-configured nutrition templates | FULLY AVAILABLE |
| WKT-006 | Create Diet Plan | Author customized meal plans with macros | FULLY AVAILABLE |
| WKT-007 | Member Diet Assignment | Link diet plans to member profiles | FULLY AVAILABLE |
| WKT-008 | Diet PDF Export | Printable nutrition schedules | FULLY AVAILABLE |

---

## 11. Facility Settings & Administration (SET)
| ID | Feature Name | Description | Status |
|---|---|---|---|
| SET-001 | Gym Details View | Facility profile (Name, Address, Contact, GSTIN) | FULLY AVAILABLE |
| SET-002 | Edit Facility Details | Update address, contact phone, or logo | FULLY AVAILABLE |
| SET-003 | Branch Management | Multi-branch configuration support | FULLY AVAILABLE |
| SET-004 | SMS Balance Management | Tracks prepaid SMS unit quota (e.g. 4,995 remaining) | FULLY AVAILABLE |
| SET-005 | Terms & Conditions Config | Customize 16-point invoice legal terms | FULLY AVAILABLE |
| SET-006 | WhatsApp Web Gateway | Browser interface to dispatch WhatsApp messages | FULLY AVAILABLE |
| SET-007 | Slot Booking Module | Gated capability requiring separate subscription | NOT ACCESSIBLE |
| SET-008 | Master Configuration API | Internal API endpoints for system defaults | FULLY AVAILABLE |
