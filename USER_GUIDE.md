# **Gym Management Software – User Guide**
### Developed by **MacWin Productions** | Software Solutions Provider

---

## **1. Introduction**

**Overview**  
Gym Management Software is an all-in-one platform designed to simplify and automate the day-to-day operations of modern gyms. This solution empowers gym owners, managers, and staff with seamless tools to manage memberships, attendance, payments, customer interactions, reporting, and overall business analytics.

**About MacWin Productions**  
MacWin Productions specializes in robust, user-friendly business applications for the fitness industry, committed to reliable and secure software solutions with proactive customer support.

**System Requirements & Supported Platforms**
- **Operating System:** Windows 7 or later
- **Memory:** Minimum 4 GB RAM (8 GB recommended)
- **Disk Space:** 500 MB free
- **Internet:** Required for email features, cloud backup
- **Supported Browsers:** Opens in your default browser via desktop app

---

## **2. Getting Started**

**Login Process**
- Open the application by double-clicking `VisionFitnessGYM.exe`.
- The app launches in your browser at [visionfitness:8000/](visionfitness:8000/)
- Enter your username, password, and select your role ("Admin" or "Staff") on the secure login page.

**Initial Setup Guide**
- Log in as Admin.
- Navigate to **System Settings** to personalize your gym name and logo.
- Define membership plans and pricing (Monthly, Quarterly, Annual, Custom, etc.).
- Configure email (SMTP) settings for reminders and notifications.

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
- OTPs sent to admin email(s) for secure workflows.

**Cloud Backup & Restore**
- Manual or automatic backup of database and configuration files ([db.sqlite3], [.env]).
- Backups can be securely emailed (with password protection).

**Data Safety & Privacy**
- Password/encrypted database support via SQLCipher.
- Staff roles and permissions strictly enforced.
- Sensitive configuration (.env) and backup guidelines included.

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
- **Cannot Login:** Check credentials and account status; use "Createsuperuser" if setting up for the first time.
- **Upload Errors:** Verify file format (.xlsx expected for Excel), confirm data columns.
- **Email Not Delivering:** Configure SMTP, use App Password for Gmail.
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

- **Current Version:** 1.0  
- **Build Path:** `C:\Clients\VFG\Vision Fitness GYM`
- **Release Date:** (see `README.txt` build metadata)
- **Latest Changes:**  
  - Initial release  
  - GDPR-compliant privacy  
  - Enhanced reporting  
  - Role and permission management  
  - CRM and lead pipeline  
  - Automated email and WhatsApp reminders

---

**Thank you for choosing MacWin Productions. Our mission is to simplify gym management through reliable, smart, and secure software solutions.**
