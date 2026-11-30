# **Gym Management Software – User Guide**
### Developed by **MacWin Productions** | Software Solutions Provider

---

## **1. Introduction**

**Overview**  
Gym Management Software is an all-in-one platform designed to simplify and automate the day-to-day operations of modern gyms. This solution empowers gym owners, managers, and staff with seamless tools to manage memberships, attendance, payments, customer interactions, reporting, and overall business analytics.

**About MacWin Productions**  
MacWin Productions specializes in robust, user-friendly business applications for the fitness industry, committed to reliable and secure software solutions with proactive customer support.

**Client build:** Skyhigh Gym & Fitness (SHG)

**System Requirements & Supported Platforms**
- **Operating System:** Windows 7 or later
- **Memory:** Minimum 4 GB RAM (8 GB recommended)
- **Disk Space:** 500 MB free
- **Internet:** Required for email features, cloud backup
- **Supported Browsers:** Opens in your default browser via desktop app

---

## **2. Getting Started**

**Forgot username / password**
- From the login page, use “Forgot username or password?”
- Username reminder is emailed to the registered address.
- Password reset requires OTP on the account email, then a new password.

**My Profile**
- Open the user menu → My Profile.
- Username, email, name, and password can be updated.
- Every change is verified by OTP sent to the admin verification email (`EXCEL_OTP_EMAIL` / `ADMIN_EMAIL`), for staff and superuser alike.
- Superusers can also change the Excel export password from Profile (saved into `.env`).

**Initial Setup Guide**
1. Copy `env.sample` to `.env` and fill SMTP, Excel password, and developer password.
2. Run migrations, then `python manage.py setup_users`.
3. Configure **two** SMTP accounts in `.env`:
   - **System/developer** (`EMAIL_HOST_*` or Resend/Brevo on web): login OTPs, login alerts, Excel OTPs, cloud backups
   - **Client** (`CLIENT_EMAIL_*` on desk; same Resend/Brevo API on web): invoices, plans, bulk BCC
4. Set gym GSTIN / SAC / place of supply under **Setting → Tax & Invoice** (or seed via `GYM_GSTIN` / `GYM_SAC_CODE` / `GYM_PLACE_OF_SUPPLY` in `.env`; UI values win at runtime).

**Dashboard Overview & Navigation**
- The left/main navigation includes: Members, CRM, Dashboard, Renewals, Expired Members, Reports, Audit Logs, Roles & Permissions, and more.
- The dashboard displays active members, expiring memberships, recent renewals, payment trends, and more.

---

## **3. Member Management**

**Member Records**
- **Add:** Click "Add New Member" > Fill in details (name, contact, plan, etc.) > Save.
- **Edit:** Click member in the list > Edit record > Save.
- **Delete:** Select the delete icon next to a member (if permitted).

**Bulk Data Import**
- Import past member lists using Excel or (optionally) SQLite files via the admin panel.
- Custom import logic handles REG number series (numeric, A-series, UQ-series).

**Membership Plans & Renewal Alerts**
- Assign or change membership plans (GP/PP) for each member.
- Dashboard/renewals list shows members due for renewal or expired—with quick actions and WhatsApp reminders.

---

## **4. Attendance Integration**

**Attendance & Absentee Checks**
- View daily/monthly reports for presence, lateness, or absentees.
- Filter by member, date, or plan.

**Absent Notifications**
- Generate and send email absent reports directly from the platform.
- Configure absentee alerts in notification settings.

---

## **5. Payment & Plans**

**Manage Membership Plans**
- Add or edit gym and personal program plans with full control of durations and fees.

**Record Payments & Receipts**
- Record new payments (cash, card, UPI, bank transfer).
- Generate branded PDF receipts or downloadable invoices for any transaction.

**Track Dues/Expired Memberships**
- Lists highlight pending payments and expired memberships for easy follow-up.
- Alerts for soon-to-expire plans.

---

## **6. CRM (Customer Relationship Management)**

**New Inquiry/Lead**
- Add leads with full details (name, contact, preferences).
- Assign source, status, priority, and staff member.

**Reminders & Follow-ups**
- Set scheduled follow-ups for each lead.
- Overdue and upcoming tasks appear in the CRM dashboard.

**Convert Lead to Member**
- One-click conversion creates a full member profile from lead data.
- Conversion logs and status updates are automatic.

**Communication Log**
- Every call, visit, WhatsApp, or email logged for each lead.
- Add notes and outcomes to build holistic histories.

---

## **7. Reports & Analytics**

**Report Generation**
- Generate attendance, payment, renewal, and member summary reports from the dashboard.
- Powerful filtering: by plan, status, date range, payment status, and more.

**Export Options**
- Export any report as Excel (XLSX) or PDF for offline review/sharing.

**Charts & Analytics**
- Visual dashboard charts show trends: active vs. expired members, payment history, member acquisition, conversions, and more.
- CRM analytics break down leads by source, status, and performance.

---

## **8. Security & Backup**

**OTP Login Security**
- OTP-based verification for admin and certain sensitive export/download actions.
- OTPs sent to configured emails (see `.env`: `EXCEL_OTP_EMAIL`, account emails).

**Cloud Backup & Restore**
- Manual or automatic backup of database and configuration files (`db.sqlite3`, `.env`).
- Backups emailed to `BACKUP_EMAIL` (password-protected with `EXCEL_PASSWORD`).

**Data Safety & Privacy**
- Password/encrypted database support via SQLCipher / Fernet packaging.
- Staff roles and permissions strictly enforced.
- Developer account (`DEVELOPER_EMAIL`) does not trigger login alert emails.

---

## **9. Additional Features**

- **Role-Based Access Control:** Full hierarchy and granular permissions for any model or system section.
- **Membership Period Suspension:** Suspend/unsuspend memberships (medical, payment, etc.) with full audit trail.
- **WhatsApp Reminders:** One-click WhatsApp links for common member reminders.
- **Data Audit Logs:** Comprehensive audit history for all user and admin actions.
- **Invoice Generation:** Professional, branded invoices for all payment records.
- **Activity Logs:** User action logging for security and tracking.

---

## **10. Admin Controls**

**Roles & Permissions Management**
- Add new roles or edit existing ones; specify detailed permissions per model.

**Update Admin Profile/Password**
- Admins can update their profile info and change passwords via their dashboard.

**System Notifications**
- Configure, test, and view system notifications and alerts (membership, attendance, CRM, system).

---

## **11. Troubleshooting & FAQs**

**Common Issues & Solutions:**
- **Cannot Login:** Complete first-time setup if prompted; check credentials and account status; re-run `setup_users` if needed.
- **Upload Errors:** Verify file format (.xlsx expected for Excel), confirm data columns.
- **Email Not Delivering:** Configure client SMTP in `.env` (Gmail App Password recommended).
- **App Not Starting:** Check for port conflicts or misconfigured `.env`.
- **Missing Data:** Restore from backed up database (`db.sqlite3`).

**Contact Support:**
- Review `app.log` for details.
- Email: **macwinproductions@gmail.com**

---

## **12. Support**

- **Email:** macwinproductions@gmail.com
- **Documentation:** Included with software (this user guide & README)
- For additional help, personalized onboarding, advanced configuration, or feature requests, contact MacWin Productions directly.

---

## **13. Version & Update History**

- **Current Version: 2.0 (SHG white-label / advanced)
- **Build Path: `C:\Clients\skyhighgym`
- **Latest Changes:**
  - Rebranded for Skyhigh Gym & Fitness (SHG)
  - Env-driven brand, SMTP, Excel password, and notification emails
  - First-time username/password setup for Admin & Staff
  - Developer login alerts skipped

---

**Thank you for choosing MacWin Productions. Our mission is to simplify gym management through reliable, smart, and secure software solutions.**
