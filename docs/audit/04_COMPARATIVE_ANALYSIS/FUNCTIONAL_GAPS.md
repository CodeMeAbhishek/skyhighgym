# Functional Gaps & Comparative Analysis

This document provides a module-by-module evaluation of functional differences between **GymOwl** and **Our Application**.

## 1. Member Management & Profiles
- **GymOwl**: Comprehensive segmentation (All, Active, Upcoming, Past, Present, Absent, Birthdays, Anniversaries). Full 360° profile with 11 sub-tabs (Memberships, Follow-ups, Payments, Report Card, Workouts, Diet, Documents, Attendance, Biometric, Health Assessment, Notes). Rich row-level actions (Vaccination, Follow-up, ID Card, Freeze, Transfer, Upgrade, Renew, Resale).
- **Our App**: Basic list with GP/PP columns and series filtering. Profile view is minimal. No formal lifecycle actions (Freeze, Transfer, Resale, Upgrade) exposed in UI.
- **Gap**: High. Our app needs a unified 360° profile view and formal subscription lifecycle actions.

## 2. Membership Plans & Packages
- **GymOwl**: Configurable packages across 5 training categories. Configurable session limits, durations (Hours, Days, Months), rack rate vs. base rate, and allowed session days (Mon-Sun).
- **Our App**: Dropdown menu on Add Member form with static choices (Annual, Monthly). No plan administration screen.
- **Gap**: Critical (P0). Subscription tiers must be configurable database entities.

## 3. Biometric & Hardware Integration
- **GymOwl**: Displays registered devices (`ESSL / FACE / AI MARS`). Supports bulk push of members and employees to eSSL terminals. Allows per-member blocking and unblocking.
- **Our App**: Ingests face check-ins and provides an unmapped-punch queue. However, it lacks a device registry, device status monitoring, and hardware command dispatch. Crucially, the UI labels phone as biometric PIN.
- **Gap**: Critical (P0). Must decouple phone from device PIN and implement device management.

## 4. Payments, Billing & Invoicing
- **GymOwl**: Complete double-entry financial ledger. Generates sequential GST tax invoices (`SHGF/2026-27/251`) with SAC 999723, CGST/SGST breakdowns, multi-mode payment splits, and PDF generation. Allows date corrections and due date extensions.
- **Our App**: Simple form inputs for Amount, Remaining Amount, and Payment Method during member creation. No dedicated invoice ledger or receipt generator.
- **Gap**: Critical (P0). Invoicing and financial tracking are essential for business operations.

## 5. Reports & Analytics
- **GymOwl**: Rich suite of filtered reports: Sales Report (with tax and payment mode breakdown), Balance Due Report, Expired Member Report, Due Membership Report, PT Sales & Commission Reports, SMS Delivery Logs. All feature one-click XLS export.
- **Our App**: No sales, financial, or multi-day attendance reports available.
- **Gap**: High (P1). Gym owners rely on daily sales and attendance reporting.

## 6. Staff, Trainers & Access Control
- **GymOwl**: Full staff directory with roles, qualifications, shift tracking, and employee attendance. Granular role-based access control matrix covering all software features.
- **Our App**: No staff management module present.
- **Gap**: High (P1). Required for trainer-member accountability and access security.
