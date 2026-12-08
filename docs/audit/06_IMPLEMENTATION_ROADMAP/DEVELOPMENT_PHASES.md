# Development Phases & Milestones

The upgrade is structured into 6 sequential development phases ordered by strict business and data dependencies.

## Phase 1: Tenant & Member Data Model Refactoring (P0)
- **Goal**: Establish multi-tenant architecture and door identity SSOT (`client_id` = 10-digit mobile = reader User ID) with `DeviceUserMapping`.
- **Tasks**:
  - Implement `Tenant` and updated `Member` models with E.164 phone normalization.
  - Implement `Device` and `DeviceUserMapping` models.
  - Build the multi-step Member Registration wizard.
  - Deliverable: Clean migrations, model tests, and member directory.

## Phase 2: Membership Packages & Invoicing Ledger (P0)
- **Goal**: Enable configurable subscription plans and compliant GST tax billing.
- **Tasks**:
  - Implement `MembershipPackage` and `Subscription` models.
  - Implement `Payment` model with sequential invoice numbers and tax breakdowns.
  - Build Invoice detail view and printable PDF generator.
  - Deliverable: Package manager and functional financial ledger.

## Phase 3: eSSL X2008 ADMS Push Integration & Attendance (P0)
- **Goal**: Seamlessly receive punches from physical attendance devices without data loss.
- **Tasks**:
  - Build dedicated ADMS receiver endpoints (`cdata.aspx`, `getrequest.aspx`, `devicecmd.aspx`).
  - Implement `AttendanceIngestEvent` table with deduplication.
  - Build daily attendance views and enhance the Unmapped Punches resolution queue.
  - Deliverable: Automated punch ingestion and device user reconciliation.

## Phase 4: Reports & Business Intelligence (P1)
- **Goal**: Equip management with daily sales, attendance, and dues reports.
- **Tasks**:
  - Implement Sales Report, Balance Due Report, and Expired Member Report.
  - Implement multi-day Attendance history report.
  - Add CSV/XLS export generators across all reports.
  - Deliverable: Exportable operational and tax reporting suite.

## Phase 5: Staff, Trainers & Access Control (P1)
- **Goal**: Manage employee roles, trainer assignments, and shift timesheets.
- **Tasks**:
  - Implement Employee directory, trainer assignment to members, and staff shift tracking.
  - Implement role-based permissions matrix.
  - Deliverable: Full HR and access control module.

## Phase 6: CRM Pipeline & Engagement (P2)
- **Goal**: Automate prospect inquiry follow-ups and trial management.
- **Tasks**:
  - Implement inquiry intake form, lead scoring, and automated follow-up queue.
  - Implement one-click lead-to-member conversion.
  - Deliverable: Complete CRM pipeline.
