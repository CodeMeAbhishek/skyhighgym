"""GET-only GymOWl admin API allowlist for Lane A CDP extract."""

from __future__ import annotations

ALLOWLIST_GET: list[dict] = [
    # Config / gym
    {'key': 'config', 'uri': 'master/get-configuration-detail', 'entity': 'config', 'paginate': False},
    {'key': 'gym_detail', 'uri': 'gym/get-gym-detail', 'entity': 'config', 'paginate': False},
    {'key': 'gym_details', 'uri': 'gym/details', 'entity': 'config', 'paginate': False},
    {'key': 'branch_list', 'uri': 'gym/branch-list', 'entity': 'config', 'paginate': False},
    # Packages + coupons
    {'key': 'membership_plans', 'uri': 'membership-plan/list', 'entity': 'packages', 'paginate': True},
    {'key': 'coupons', 'uri': 'coupon/coupon-list', 'entity': 'coupons', 'paginate': True},
    # Employees
    {'key': 'employees', 'uri': 'employees/list', 'entity': 'employees', 'paginate': True},
    {'key': 'trainers', 'uri': 'employees/trainer-list', 'entity': 'employees', 'paginate': True},
    # Members
    # Prefer get-list (returns member_list JSON). get-members-list often returns empty pages.
    {'key': 'members_get_list', 'uri': 'members/get-list', 'entity': 'members', 'paginate': False},
    {'key': 'members_list', 'uri': 'members/get-members-list', 'entity': 'members', 'paginate': True},
    {'key': 'member_detail', 'uri': 'members/get-member-detail', 'entity': 'members', 'paginate': False, 'param': 'id'},
    {'key': 'staff_list', 'uri': 'master/get-staff-list', 'entity': 'employees', 'paginate': False},
    # Memberships
    {'key': 'membership_list', 'uri': 'membership/list', 'entity': 'memberships', 'paginate': True},
    {'key': 'membership_detail', 'uri': 'membership/get-membership-detail', 'entity': 'memberships', 'paginate': False, 'param': 'id'},
    # Payments
    {'key': 'payment_list', 'uri': 'payment/list', 'entity': 'payments', 'paginate': True},
    {'key': 'invoice_detail', 'uri': 'payment/invoice-detail', 'entity': 'payments', 'paginate': False, 'param': 'id'},
    {'key': 'payment_log', 'uri': 'payment/payment-log', 'entity': 'payments', 'paginate': True},
    {'key': 'member_payment_history', 'uri': 'members/get-memberships-payment-history-list', 'entity': 'payments', 'paginate': True},
    # Enquiry / follow-up / trials
    {'key': 'enquiry_list', 'uri': 'enquiry/get-enq-list', 'entity': 'enquiry', 'paginate': True},
    {'key': 'follow_up_list', 'uri': 'follow-up/list', 'entity': 'follow_up', 'paginate': True},
    {'key': 'trial_list', 'uri': 'trial/list', 'entity': 'trials', 'paginate': True},
    # Expenses / devices / attendance
    {'key': 'expenses', 'uri': 'expenses/details', 'entity': 'expenses', 'paginate': True},
    {'key': 'devices', 'uri': 'biometric/list', 'entity': 'devices', 'paginate': True},
    {'key': 'attendance', 'uri': 'master/get-attendence', 'entity': 'attendance', 'paginate': True},
]

# UI export routes (Lane B) — human OTP where gated
UI_EXPORT_ROUTES: list[dict] = [
    {'uri': 'members/list-csv', 'name': 'members_list.csv', 'on_disk': 'members.xlsx'},
    {'uri': 'membership/csv', 'name': 'memberships.csv', 'on_disk': 'memberships (1).xlsx'},
    {'uri': 'enquiry/export-csv', 'name': 'enquiry_export.csv', 'on_disk': None},
    {'uri': 'follow-up/export-csv', 'name': 'follow_up_export.csv', 'on_disk': 'followups.xlsx'},
    {'uri': 'expenses/csv-export', 'name': 'expenses.csv', 'on_disk': 'expense.xlsx'},
    {'uri': 'coupon/export-csv', 'name': 'coupons.csv', 'on_disk': None},
    {'uri': 'report/sales-report-csv', 'name': 'sales_report.csv', 'on_disk': 'sale_report (1).xlsx'},
    {'uri': 'report/balance-due-report-csv', 'name': 'balance_due.csv', 'on_disk': 'balance_due_report (1).xlsx'},
    {'uri': 'report/due-membership-report-csv', 'name': 'due_membership.csv', 'on_disk': 'due_membership_report.xlsx'},
    {'uri': 'report/expired-member-report-csv', 'name': 'expired_members.csv', 'on_disk': 'expired_member_report (1).xlsx'},
    {'uri': 'report/pt-sales-report-csv', 'name': 'pt_sales.csv', 'on_disk': 'pt_report.xlsx'},
    {'uri': 'employees/attendance-csv-export', 'name': 'emp_attendance.csv', 'on_disk': 'emp_attendance_report.xlsx'},
]


def to_json() -> dict:
    return {
        'base': 'https://admin.gymowl.in',
        'methods': ['GET'],
        'endpoints': ALLOWLIST_GET,
        'ui_exports': UI_EXPORT_ROUTES,
        'safety': 'GET-only; no save/delete/SMS/device commands; no OTP automation',
    }
