import io
import re
import datetime
import json
from decimal import Decimal
from django.conf import settings
from django.utils import timezone

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter

from dateutil.relativedelta import relativedelta

from .models import (
    AttendanceRecord,
    Coupon,
    DeviceUserMapping,
    Employee,
    Member,
    MemberBodyProfile,
    MemberMembership,
    MemberPlan,
    MemberReferralReward,
    MembershipPackage,
    PaymentHistory,
    PaymentInvoiceLine,
)
from .utils.email_helpers import get_backup_emails


def _naive_dt(val):
    """Strip timezone for Excel-safe datetime cells."""
    if val is None:
        return None
    if getattr(val, 'tzinfo', None):
        return timezone.localtime(val).replace(tzinfo=None)
    return val


def _natural_sort_key(value):
    if value is None:
        return []
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"([0-9]+)", str(value))]


def _calc_months_inclusive(start_date, end_date):
    if not start_date or not end_date:
        return "N/A"
    # Use pure calendar month difference between DB dates.
    # This matches expectations for memberships like 16-Jul-2025 to 15-Jul-2026 => 12 months
    # and 15-Jul-2025 to 15-Jul-2026 => 12 months.
    months = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)
    return max(months, 1)


def _infer_duration_label(start_date, end_date, plan_fallback=None):
    """Return a human-friendly duration based on start/end dates.
    Falls back to provided plan_fallback when dates are missing.
    Shows exact months for most memberships, only shows days for 15-20 day memberships.
    """
    if not start_date or not end_date:
        return plan_fallback or "N/A"
    days = (end_date - start_date).days
    if days <= 1:
        return "1 Day"
    # Only show days when membership is around 15-20 days
    if 15 <= days <= 20:
        return f"{days} Days"
    
    # Calculate exact months by comparing year and month directly
    year_diff = end_date.year - start_date.year
    month_diff = end_date.month - start_date.month
    day_diff = end_date.day - start_date.day
    
    # Total months from year and month difference
    total_months = year_diff * 12 + month_diff
    
    # If the end day is before the start day, we haven't completed the month yet
    if day_diff < 0:
        total_months -= 1
    
    # Ensure we have at least 1 month if days >= 28 (approximately a month)
    if total_months <= 0 and days >= 28:
        total_months = 1
    
    # Handle edge cases
    if total_months == 0:
        # Less than a month but not in 15-20 day range
        if days < 15:
            return f"{days} Days"
        return "1 Month"
    if total_months == 1:
        return "1 Month"
    return f"{total_months} Months"


def _safe_number(val):
    """Return floats for Decimal/number inputs to avoid Decimal InvalidOperation in Excel."""
    if isinstance(val, Decimal):
        try:
            return float(val)
        except Exception:
            return str(val)
    return val


def _format_notes(notes):
    """
    Make payment notes client-readable.
    If JSON with raw info, render a concise string; otherwise return the original text.
    """
    if not notes:
        return ''
    data = notes
    if isinstance(notes, str):
        try:
            data = json.loads(notes)
        except Exception:
            return notes

    if isinstance(data, dict):
        parts = []
        sheet = data.get("sheet")
        row_idx = data.get("row_index")
        raw = data.get("raw") or {}
        if sheet:
            if row_idx is not None:
                parts.append(f"{sheet} (row {row_idx})")
            else:
                parts.append(sheet)
        if isinstance(raw, dict):
            for k, v in raw.items():
                if v is None:
                    continue
                parts.append(f"{k.replace('_', ' ').title()}: {v}")
        elif raw:
            parts.append(str(raw))
        return "; ".join(parts) if parts else notes
    return str(notes)

def _populate_sheet(ws, headers, rows, date_cols=None):
    header_font = Font(bold=True, color="FFFFFF")
    header_alignment = Alignment(horizontal='center', vertical='center')
    cell_alignment = Alignment(horizontal='left', vertical='center')
    header_fill_color = PatternFill(start_color="4F81BD", end_color="4F81BD", fill_type="solid")

    date_cols = set(date_cols or [])

    for cidx, title in enumerate(headers, 1):
        cell = ws.cell(row=1, column=cidx, value=title)
        cell.font = header_font
        cell.alignment = header_alignment
        cell.fill = header_fill_color
        ws.column_dimensions[get_column_letter(cidx)].width = 20

    for ridx, row in enumerate(rows, 2):
        for cidx, val in enumerate(row, 1):
            cell_val = _safe_number(val)
            cell = ws.cell(row=ridx, column=cidx, value=cell_val)
            cell.alignment = cell_alignment
            if cidx in date_cols and isinstance(cell_val, (datetime.date, datetime.datetime)):
                cell.number_format = 'DD-MM-YYYY'


def _get_primary_membership(member):
    """
    Return the first Gym GP membership for export sheets so the data reflects
    the original join date even if the member has renewed multiple times.
    Falls back to the earliest membership when no Gym GP record exists.
    """
    gym_gp = member.memberships.filter(membership_type='Gym', program_type='GP').order_by('start_date', 'pk').first()
    if gym_gp:
        return gym_gp
    return member.memberships.order_by('start_date', 'pk').first()


def _member_export_row(member):
    primary = _get_primary_membership(member)
    phone = member.phone or "Not provided"
    email = member.email or ""
    gender = member.get_gender_display() if member.gender else ""
    dob = member.dob
    aadhaar = member.aadhaar_number or ""
    transferred_to = getattr(primary, 'transferred_to', None)
    transferred_from = getattr(primary, 'transferred_from', None)
    transferred_at = getattr(primary, 'transferred_at', None)
    if transferred_at and getattr(transferred_at, 'tzinfo', None):
        transferred_at = transferred_at.replace(tzinfo=None)
    transfer_notes = getattr(primary, 'notes', '') if primary else ''
    duration = _infer_duration_label(
        primary.start_date,
        primary.end_date,
        getattr(primary, 'plan', None)
    ) if primary else "N/A"
    start_date = primary.start_date if primary else None
    end_date = primary.end_date if primary else None
    program_type = primary.get_program_type_display() if primary else "N/A"
    status = primary.get_status() if primary else "N/A"
    months = _calc_months_inclusive(start_date, end_date) if primary else "N/A"
    cloud_id = (member.photo_cloudinary_id or '').strip()
    has_photo = 'Yes' if cloud_id else 'No'
    return [
        member.pk,       # 1 Member DB ID
        member.reg_no,   # 2
        member.name,     # 3
        phone,           # 4
        email,           # 5
        gender,          # 6
        dob,             # 7
        aadhaar,         # 8
        has_photo,       # 9
        cloud_id,        # 10 Photo Cloudinary ID
        member.referred_by_id or '',
        member.referred_by.reg_no if member.referred_by_id else '',
        member.referred_by.name if member.referred_by_id else '',
        duration,        # 14
        months,          # 15
        start_date,      # 16
        end_date,        # 17
        program_type,    # 18
        status,          # 19
        transferred_to.reg_no if transferred_to else '',
        transferred_from.reg_no if transferred_from else '',
        transferred_at,  # 22
        transfer_notes,
    ]


def generate_excel_file(all_members=False, member_ids=None, all_renewals=False, renewal_ids=None,
                        all_pps=False, pp_ids=None, all_payments=False, payment_ids=None,
                        include_payment_info_in_sheets=False, all_plans=False, all_attendance=False,
                        include_hidden=False):
    # Hidden members stay out of every export, including the owner backup.
    _members = Member.all_objects if include_hidden else Member.objects
    _memberships = MemberMembership.all_objects if include_hidden else MemberMembership.objects
    _payments = PaymentHistory.all_objects if include_hidden else PaymentHistory.objects
    _attendance = AttendanceRecord.all_objects if include_hidden else AttendanceRecord.objects
    wb = Workbook()
    if 'Sheet' in wb.sheetnames:
        wb.remove(wb['Sheet'])

    base_headers = [
        "Member DB ID",
        "REG No",
        "Name",
        "Contact Phone",
        "Email",
        "Gender",
        "Date of Birth",
        "Aadhaar Number",
        "Has Photo",
        "Photo Cloudinary ID",
        "Referred By DB ID",
        "Referred By Reg No",
        "Referred By Name",
        "Duration",
        "Months Duration",
        "Membership Start Date",
        "Membership End Date",
        "Program Type",
        "Status",
        "Transferred To",
        "Transferred From",
        "Transferred At",
        "Membership Notes",
    ]

    # ---- Members (grouped by REG series to keep existing UX) ----
    if all_members:
        qs = _members.all().prefetch_related('memberships', 'payments').select_related('referred_by')
        # Initialize series lists for all supported series
        series_dict = {
            'NUM': [],  # Numeric series
            'A': [],
            'B': [],
            'C': [],
            'D': [],
            'E': [],
            'UQ': [],
            'OTHER': []  # Any other non-standard series
        }
        
        for m in qs:
            rn = (m.reg_no or '').strip().upper()
            if rn.isdigit():
                series_dict['NUM'].append(m)
            elif rn.startswith('UQ'):
                series_dict['UQ'].append(m)
            elif len(rn) > 1 and rn[0] in ['A', 'B', 'C', 'D', 'E'] and rn[1:].isdigit():
                # Check if it's a valid letter series (A1, B2, C3, etc.)
                series_letter = rn[0]
                series_dict[series_letter].append(m)
            else:
                # Any other format goes to OTHER
                series_dict['OTHER'].append(m)

        # Define the order and titles for series sheets
        series_order = [
            ('NUM', 'Numeric Series'),
            ('A', 'A Series'),
            ('B', 'B Series'),
            ('C', 'C Series'),
            ('D', 'D Series'),
            ('E', 'E Series'),
            ('UQ', 'UQ Series'),
            ('OTHER', 'Other Series'),
        ]
        
        for series_key, title in series_order:
            members_list = series_dict.get(series_key, [])
            if members_list:
                ws = wb.create_sheet(title=title)
                sorted_members = sorted(members_list, key=lambda x: _natural_sort_key(x.reg_no))
                rows = []
                for m in sorted_members:
                    row = _member_export_row(m)
                    # ensure datetime fields are naive (start, end, transferred_at) — 0-based
                    for idx in (14, 15, 20):
                        if isinstance(row[idx], datetime.datetime) and row[idx].tzinfo:
                            row[idx] = row[idx].replace(tzinfo=None)
                    rows.append(row)
                # Dates: DOB (7), start (16), end (17), transferred_at (22) — 1-based
                _populate_sheet(ws, base_headers, rows, date_cols=[7, 16, 17, 22])

        # Structural Members table (exact DB columns for restore)
        ws = wb.create_sheet(title="Members DB")
        member_db_headers = [
            "id",
            "reg_no",
            "name",
            "first_name",
            "last_name",
            "phone",
            "client_id",
            "email",
            "email_verified",
            "email_verified_at",
            "gender",
            "dob",
            "aadhaar_number",
            "has_aadhaar_card",
            "blood_group",
            "address",
            "emergency_contact_name",
            "emergency_contact_number",
            "marital_status",
            "anniversary_date",
            "is_vaccinated",
            "gstin",
            "firm_name",
            "firm_employee_name",
            "firm_address",
            "is_device_blocked",
            "referred_by_id",
            "referred_by_reg_no",
            "photo_cloudinary_id",
        ]
        if include_hidden:
            member_db_headers.append("is_hidden")
        member_db_rows = []
        for m in sorted(qs, key=lambda x: x.pk or 0):
            member_db_rows.append([
                m.pk,
                m.reg_no,
                m.name,
                m.first_name or '',
                m.last_name or '',
                m.phone or '',
                m.client_id or '',
                m.email or '',
                'Yes' if m.email_verified else 'No',
                _naive_dt(m.email_verified_at) or '',
                m.gender or '',
                m.dob,
                m.aadhaar_number or '',
                '' if m.has_aadhaar_card is None else ('Yes' if m.has_aadhaar_card else 'No'),
                m.blood_group or '',
                m.address or '',
                m.emergency_contact_name or '',
                m.emergency_contact_number or '',
                m.marital_status or '',
                m.anniversary_date,
                '' if m.is_vaccinated is None else ('Yes' if m.is_vaccinated else 'No'),
                m.gstin or '',
                m.firm_name or '',
                m.firm_employee_name or '',
                m.firm_address or '',
                'Yes' if m.is_device_blocked else 'No',
                m.referred_by_id or '',
                m.referred_by.reg_no if m.referred_by_id else '',
                (m.photo_cloudinary_id or '').strip(),
            ] + (['Yes' if m.is_hidden else 'No'] if include_hidden else []))
        _populate_sheet(ws, member_db_headers, member_db_rows, date_cols=[10, 12, 20])

        # Membership packages catalogue (needed before memberships for restore)
        packages = MembershipPackage.objects.all().order_by('sort_order', 'name', 'pk')
        ws = wb.create_sheet(title="Packages DB")
        pkg_headers = [
            "id",
            "name",
            "category",
            "duration_value",
            "duration_unit",
            "session_limit",
            "rack_rate",
            "base_rate",
            "tax_rate_percent",
            "program_type",
            "upgrade_grace_days",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        pkg_rows = []
        for pkg in packages:
            pkg_rows.append([
                pkg.pk,
                pkg.name,
                pkg.category,
                pkg.duration_value,
                pkg.duration_unit,
                pkg.session_limit if pkg.session_limit is not None else '',
                _safe_number(pkg.rack_rate),
                _safe_number(pkg.base_rate),
                _safe_number(pkg.tax_rate_percent),
                pkg.program_type,
                pkg.upgrade_grace_days,
                'Yes' if pkg.is_active else 'No',
                pkg.sort_order,
                _naive_dt(pkg.created_at) or '',
                _naive_dt(pkg.updated_at) or '',
            ])
        _populate_sheet(ws, pkg_headers, pkg_rows, date_cols=[14, 15])

        # Coupons catalogue
        coupons = Coupon.objects.select_related('created_by').order_by('pk')
        ws = wb.create_sheet(title="Coupons DB")
        coupon_headers = [
            "id",
            "code",
            "description",
            "discount_type",
            "value",
            "max_redemptions",
            "valid_until",
            "status",
            "created_by_id",
            "created_by_username",
            "created_at",
            "updated_at",
        ]
        coupon_rows = []
        for c in coupons:
            coupon_rows.append([
                c.pk,
                c.code,
                c.description or '',
                c.discount_type,
                _safe_number(c.value),
                c.max_redemptions,
                c.valid_until,
                c.status,
                c.created_by_id or '',
                c.created_by.username if c.created_by_id else '',
                _naive_dt(c.created_at) or '',
                _naive_dt(c.updated_at) or '',
            ])
        _populate_sheet(ws, coupon_headers, coupon_rows, date_cols=[7, 11, 12])

        # Employees (trainers / staff) for membership FK restore
        employees = Employee.objects.select_related('user').order_by('pk')
        ws = wb.create_sheet(title="Employees DB")
        emp_headers = [
            "id",
            "name",
            "phone",
            "email",
            "job_role",
            "job_roles",
            "employee_type",
            "activities",
            "gender",
            "marital_status",
            "date_of_birth",
            "anniversary_date",
            "joining_date",
            "address",
            "emergency_contact_name",
            "emergency_contact_phone",
            "shift1_in_time",
            "shift1_out_time",
            "shift2_in_time",
            "shift2_out_time",
            "is_active",
            "user_id",
            "user_username",
            "notes",
            "created_at",
            "updated_at",
        ]
        emp_rows = []
        for e in employees:
            emp_rows.append([
                e.pk,
                e.name,
                e.phone or '',
                e.email or '',
                e.job_role,
                ','.join(e.get_job_role_slugs()),
                e.get_employee_type_display() if e.employee_type else '',
                e.activities or '',
                e.get_gender_display() if e.gender else '',
                e.get_marital_status_display() if e.marital_status else '',
                e.date_of_birth or '',
                e.anniversary_date or '',
                e.joining_date or '',
                e.address or '',
                e.emergency_contact_name or '',
                e.emergency_contact_phone or '',
                str(e.shift1_in_time) if e.shift1_in_time else '',
                str(e.shift1_out_time) if e.shift1_out_time else '',
                str(e.shift2_in_time) if e.shift2_in_time else '',
                str(e.shift2_out_time) if e.shift2_out_time else '',
                'Yes' if e.is_active else 'No',
                e.user_id or '',
                e.user.username if e.user_id else '',
                e.notes or '',
                _naive_dt(e.created_at) or '',
                _naive_dt(e.updated_at) or '',
            ])
        _populate_sheet(ws, emp_headers, emp_rows, date_cols=[9, 10, 11, 25, 26])

        # Structural Memberships table
        memberships = (
            _memberships
            .select_related(
                'member',
                'package',
                'trainer',
                'assigned_trainer',
                'transferred_to',
                'transferred_from',
                'suspended_by',
                'transferred_by',
            )
            .order_by('member_id', 'start_date', 'pk')
        )
        if memberships.exists():
            ws = wb.create_sheet(title="Memberships DB")
            mm_headers = [
                "id",
                "member_id",
                "member_reg_no",
                "package_id",
                "package_name",
                "trainer_id",
                "trainer_name",
                "assigned_trainer_id",
                "assigned_trainer_name",
                "membership_type",
                "plan",
                "program_type",
                "start_date",
                "end_date",
                "add_on_days",
                "status",
                "notes",
                "is_suspended",
                "suspension_start_date",
                "suspension_end_date",
                "suspension_reason",
                "suspended_by_id",
                "suspended_by_username",
                "suspended_at",
                "freeze_count",
                "freeze_pending",
                "transferred_to_id",
                "transferred_to_reg_no",
                "transferred_from_id",
                "transferred_from_reg_no",
                "transferred_at",
                "transferred_by_id",
                "transferred_by_username",
            ]
            mm_rows = []
            for mm in memberships:
                mm_rows.append([
                    mm.pk,
                    mm.member_id,
                    mm.member.reg_no if mm.member_id else '',
                    mm.package_id or '',
                    mm.package.name if mm.package_id else '',
                    mm.trainer_id or '',
                    mm.trainer.name if mm.trainer_id else '',
                    mm.assigned_trainer_id or '',
                    mm.assigned_trainer.name if mm.assigned_trainer_id else '',
                    mm.membership_type,
                    mm.plan,
                    mm.program_type,
                    mm.start_date,
                    mm.end_date,
                    mm.add_on_days or 0,
                    mm.status or '',
                    mm.notes or '',
                    'Yes' if mm.is_suspended else 'No',
                    mm.suspension_start_date,
                    mm.suspension_end_date,
                    mm.suspension_reason or '',
                    mm.suspended_by_id or '',
                    mm.suspended_by.username if mm.suspended_by_id else '',
                    _naive_dt(mm.suspended_at) or '',
                    mm.freeze_count or 0,
                    'Yes' if mm.freeze_pending else 'No',
                    mm.transferred_to_id or '',
                    mm.transferred_to.reg_no if mm.transferred_to_id else '',
                    mm.transferred_from_id or '',
                    mm.transferred_from.reg_no if mm.transferred_from_id else '',
                    _naive_dt(mm.transferred_at) or '',
                    mm.transferred_by_id or '',
                    mm.transferred_by.username if mm.transferred_by_id else '',
                ])
            _populate_sheet(
                ws,
                mm_headers,
                mm_rows,
                date_cols=[13, 14, 19, 20, 24, 31],
            )

        # Device user mappings (door PIN ↔ member)
        dum_qs = (
            DeviceUserMapping.objects
            .select_related('member', 'device', 'linked_by')
            .order_by('pk')
        )
        if dum_qs.exists():
            ws = wb.create_sheet(title="Device Mappings DB")
            dum_headers = [
                "id",
                "device_id",
                "device_serial",
                "member_id",
                "member_reg_no",
                "device_user_id",
                "mapping_source",
                "is_active",
                "linked_by_id",
                "linked_by_username",
                "linked_at",
                "created_at",
                "updated_at",
            ]
            dum_rows = []
            for dum in dum_qs:
                dum_rows.append([
                    dum.pk,
                    dum.device_id or '',
                    dum.device.serial_number if dum.device_id else '',
                    dum.member_id or '',
                    dum.member.reg_no if dum.member_id else '',
                    dum.device_user_id,
                    dum.mapping_source,
                    'Yes' if dum.is_active else 'No',
                    dum.linked_by_id or '',
                    dum.linked_by.username if dum.linked_by_id else '',
                    _naive_dt(dum.linked_at) or '',
                    _naive_dt(dum.created_at) or '',
                    _naive_dt(dum.updated_at) or '',
                ])
            _populate_sheet(ws, dum_headers, dum_rows, date_cols=[11, 12, 13])

    # ---- Renewals (list of gym membership periods) ----
    if all_renewals:
        rqs = (_memberships
               .filter(membership_type='Gym')
               .select_related('member')
               .order_by('member__reg_no', '-start_date'))
        items = sorted(list(rqs), key=lambda r: _natural_sort_key(r.member.reg_no))
        if items:
            ws = wb.create_sheet(title="Renewals")
            headers = ["Member REG No", "Member Name", "Start Date", "End Date", "Duration"]
            if include_payment_info_in_sheets:
                headers += ["Payment Amount", "Payment Rem. Amount", "Payment Type", "Payment Notes"]
            rows = []
            for r in items:
                duration = _infer_duration_label(r.start_date, r.end_date, r.plan)
                row = [r.member.reg_no, r.member.name, r.start_date, r.end_date, duration]
                if include_payment_info_in_sheets:
                    from members.templatetags.payment_tags import latest_sale_payment_for_period
                    pay = latest_sale_payment_for_period(r)
                    row += [
                        pay.amount if pay and pay.amount is not None else 'N/A',
                        pay.rem_amount if pay and pay.rem_amount is not None else 'N/A',
                        pay.get_payment_type_display() if pay else 'N/A',
                        _format_notes(pay.notes) if pay and pay.notes is not None else 'N/A',
                    ]
                rows.append(row)
            _populate_sheet(ws, headers, rows, date_cols=[3, 4])

    # ---- Personal Programme periods ----
    if all_pps:
        pqs = (_memberships
               .filter(program_type='PP')
               .select_related('member')
               .order_by('member__reg_no', '-start_date'))
        items = sorted(list(pqs), key=lambda pp: _natural_sort_key(pp.member.reg_no))
        if items:
            ws = wb.create_sheet(title="PP Membership Details")
            headers = ["Member REG No", "Member Name", "PP Duration", "Start Date", "End Date", "Status"]
            if include_payment_info_in_sheets:
                headers += ["PP Payment Amount", "PP Payment Rem. Amount", "PP Payment Notes"]
            rows = []
            for pp in items:
                start = pp.start_date
                end = pp.end_date
                if hasattr(start, 'tzinfo') and start and start.tzinfo:
                    start = start.replace(tzinfo=None)
                if hasattr(end, 'tzinfo') and end and end.tzinfo:
                    end = end.replace(tzinfo=None)
                duration = _infer_duration_label(pp.start_date, pp.end_date, pp.plan)
                row = [pp.member.reg_no, pp.member.name, duration, start, end, pp.get_status()]
                if include_payment_info_in_sheets:
                    pay = _payments.filter(member=pp.member, payment_date=pp.start_date, payment_type='PP').first()
                    row += [
                        _safe_number(pay.amount) if pay and pay.amount is not None else 'N/A',
                        _safe_number(pay.rem_amount) if pay and pay.rem_amount is not None else 'N/A',
                        _format_notes(pay.notes) if pay and pay.notes is not None else 'N/A',
                    ]
                rows.append(row)
            _populate_sheet(ws, headers, rows, date_cols=[4, 5])

    # ---- Payments ----
    if all_payments:
        pqs = (
            _payments.all()
            .select_related('member', 'period', 'period__package', 'coupon', 'created_by')
            .order_by('member__reg_no', '-payment_date')
        )
        items = sorted(list(pqs), key=lambda p: _natural_sort_key(p.member.reg_no))
        ws = wb.create_sheet(title="Payment History")
        headers = [
            "Member REG No",
            "Member Name",
            "Payment Date",
            "Invoice Number",
            "Amount",
            "Remaining Amount",
            "Discount Amount",
            "Surcharge Amount",
            "CGST",
            "SGST",
            "Coupon Code",
            "Payment Type",
            "Payment Method",
            "Package",
            "Duration",
            "Transaction ID",
            "Created By",
            "Notes",
        ]
        rows = []
        for p in items:
            # derive duration from the linked membership period if available
            if getattr(p, 'period', None):
                dur = _infer_duration_label(
                    getattr(p.period, 'start_date', None),
                    getattr(p.period, 'end_date', None),
                    getattr(p.period, 'plan', None),
                )
                pkg_name = p.period.package.name if p.period.package_id else ''
            else:
                dur = "N/A"
                pkg_name = ''
            pay_dt = p.payment_date
            if hasattr(pay_dt, 'tzinfo') and pay_dt and pay_dt.tzinfo:
                pay_dt = pay_dt.replace(tzinfo=None)
            created_by_label = ''
            if p.created_by_id:
                created_by_label = (
                    (p.created_by.get_full_name() or '').strip()
                    or (p.created_by.username or '')
                )
            rows.append([
                p.member.reg_no,
                p.member.name,
                pay_dt,
                p.invoice_number or '',
                _safe_number(p.amount) if p.amount is not None else 'N/A',
                _safe_number(p.rem_amount) if p.rem_amount is not None else 'N/A',
                _safe_number(p.discount_amount) if p.discount_amount is not None else '',
                _safe_number(p.surcharge_amount) if p.surcharge_amount is not None else '',
                _safe_number(p.cgst_amount) if p.cgst_amount is not None else '',
                _safe_number(p.sgst_amount) if p.sgst_amount is not None else '',
                p.coupon_code or (p.coupon.code if p.coupon_id else ''),
                p.get_payment_type_display(),
                p.payment_method or '',
                pkg_name,
                dur,
                p.transaction_id or '',
                created_by_label,
                _format_notes(p.notes) if p.notes is not None else 'N/A',
            ])
        _populate_sheet(ws, headers, rows, date_cols=[3])

        # Structural payments table for restore
        ws = wb.create_sheet(title="Payments DB")
        pay_headers = [
            "id",
            "member_id",
            "member_reg_no",
            "period_id",
            "payment_date",
            "invoice_date",
            "amount",
            "rem_amount",
            "rem_amount_due_date",
            "discount_amount",
            "surcharge_amount",
            "cgst_amount",
            "sgst_amount",
            "apply_taxes",
            "generate_invoice",
            "invoice_number",
            "payment_type",
            "payment_method",
            "transaction_id",
            "bank_name",
            "cheque_number",
            "approve_code",
            "card_type",
            "upi_or_ref",
            "coupon_id",
            "coupon_code",
            "refers_to_id",
            "created_by_id",
            "created_by_username",
            "notes",
        ]
        pay_rows = []
        for p in _payments.select_related('member', 'coupon', 'created_by').order_by('pk'):
            pay_rows.append([
                p.pk,
                p.member_id,
                p.member.reg_no if p.member_id else '',
                p.period_id or '',
                p.payment_date,
                p.invoice_date,
                _safe_number(p.amount) if p.amount is not None else '',
                _safe_number(p.rem_amount) if p.rem_amount is not None else '',
                p.rem_amount_due_date,
                _safe_number(p.discount_amount) if p.discount_amount is not None else '',
                _safe_number(p.surcharge_amount) if p.surcharge_amount is not None else '',
                _safe_number(p.cgst_amount) if p.cgst_amount is not None else '',
                _safe_number(p.sgst_amount) if p.sgst_amount is not None else '',
                'Yes' if p.apply_taxes else 'No',
                'Yes' if p.generate_invoice else 'No',
                p.invoice_number or '',
                p.payment_type,
                p.payment_method or '',
                p.transaction_id or '',
                p.bank_name or '',
                p.cheque_number or '',
                p.approve_code or '',
                p.card_type or '',
                p.upi_or_ref or '',
                p.coupon_id or '',
                p.coupon_code or '',
                p.refers_to_id or '',
                p.created_by_id or '',
                p.created_by.username if p.created_by_id else '',
                p.notes or '',
            ])
        _populate_sheet(ws, pay_headers, pay_rows, date_cols=[5, 6, 9])

        # Invoice line items (multi-plan bills)
        line_qs = (
            PaymentInvoiceLine.objects
            .exclude(payment__member__is_hidden=True)
            .select_related('payment', 'payment__member', 'period', 'package')
            .order_by('payment_id', 'line_no', 'pk')
        )
        if include_hidden:
            line_qs = (
                PaymentInvoiceLine.objects
                .select_related('payment', 'payment__member', 'period', 'package')
                .order_by('payment_id', 'line_no', 'pk')
            )
        if line_qs.exists():
            ws = wb.create_sheet(title="Invoice Lines DB")
            line_headers = [
                "id",
                "payment_id",
                "member_reg_no",
                "invoice_number",
                "period_id",
                "package_id",
                "package_name",
                "line_no",
                "plan_name",
                "program_type",
                "program_label",
                "duration_label",
                "sessions",
                "start_date",
                "end_date",
                "amount",
            ]
            line_rows = []
            for line in line_qs:
                pay = line.payment
                line_rows.append([
                    line.pk,
                    line.payment_id,
                    pay.member.reg_no if pay and pay.member_id else '',
                    pay.invoice_number if pay else '',
                    line.period_id or '',
                    line.package_id or '',
                    line.package.name if line.package_id else '',
                    line.line_no,
                    line.plan_name or '',
                    line.program_type or '',
                    line.program_label or '',
                    line.duration_label or '',
                    line.sessions if line.sessions is not None else '',
                    line.start_date,
                    line.end_date,
                    _safe_number(line.amount),
                ])
            _populate_sheet(ws, line_headers, line_rows, date_cols=[14, 15])

    # ---- Transfers ----
    transfers = _memberships.filter(transferred_to__isnull=False)
    if transfers.exists():
        ws = wb.create_sheet(title="Transfers")
        headers = [
            "From Member REG No",
            "From Member Name",
            "To Member REG No",
            "To Member Name",
            "Membership Type",
            "Program Type",
            "Plan",
            "Start Date",
            "End Date",
            "Transferred At",
            "Membership Notes",
        ]
        rows = []
        for t in transfers.select_related('member', 'transferred_to'):
            start = t.start_date
            end = t.end_date
            moved_at = t.transferred_at
            if hasattr(start, 'tzinfo') and start and start.tzinfo:
                start = start.replace(tzinfo=None)
            if hasattr(end, 'tzinfo') and end and end.tzinfo:
                end = end.replace(tzinfo=None)
            if hasattr(moved_at, 'tzinfo') and moved_at and moved_at.tzinfo:
                moved_at = moved_at.replace(tzinfo=None)
            rows.append([
                t.member.reg_no,
                t.member.name,
                t.transferred_to.reg_no if t.transferred_to else '',
                t.transferred_to.name if t.transferred_to else '',
                t.membership_type,
                t.get_program_type_display(),
                t.plan,
                start,
                end,
                moved_at,
                t.notes or '',
            ])
        _populate_sheet(ws, headers, rows, date_cols=[8, 9, 10])

    # ---- Member body profiles (latest inputs for plan generator) ----
    if all_plans or all_members:
        profiles = (
            MemberBodyProfile.objects
            .select_related('member')
            .order_by('member__reg_no')
        )
        items = sorted(list(profiles), key=lambda p: _natural_sort_key(p.member.reg_no))
        if items:
            ws = wb.create_sheet(title="Body Profiles")
            headers = [
                "Member REG No",
                "Member Name",
                "Age",
                "Sex",
                "Height (cm)",
                "Weight (kg)",
                "Goal",
                "Activity Level",
                "Workouts / Week",
                "Equipment",
                "Diet Preference",
                "Injuries / Notes",
                "Updated At",
            ]
            rows = []
            for bp in items:
                updated = bp.updated_at
                if hasattr(updated, 'tzinfo') and updated and updated.tzinfo:
                    updated = timezone.localtime(updated).replace(tzinfo=None)
                rows.append([
                    bp.member.reg_no,
                    bp.member.name,
                    bp.age,
                    bp.get_sex_display() if hasattr(bp, 'get_sex_display') else bp.sex,
                    _safe_number(bp.height_cm),
                    _safe_number(bp.weight_kg),
                    bp.get_goal_display() if hasattr(bp, 'get_goal_display') else bp.goal,
                    bp.get_activity_level_display() if hasattr(bp, 'get_activity_level_display') else bp.activity_level,
                    bp.workouts_per_week,
                    bp.get_equipment_display() if hasattr(bp, 'get_equipment_display') else bp.equipment,
                    bp.get_diet_preference_display() if hasattr(bp, 'get_diet_preference_display') else bp.diet_preference,
                    bp.injuries_notes or '',
                    updated,
                ])
            _populate_sheet(ws, headers, rows, date_cols=[13])

    # ---- Saved member fitness plans ----
    if all_plans or all_members:
        plans = (
            MemberPlan.objects
            .select_related('member', 'created_by')
            .order_by('member__reg_no', '-created_at')
        )
        items = sorted(list(plans), key=lambda p: (_natural_sort_key(p.member.reg_no), -(p.pk or 0)))
        if items:
            ws = wb.create_sheet(title="Member Plans")
            headers = [
                "Plan ID",
                "Member REG No",
                "Member Name",
                "Created At",
                "Created By",
                "Emailed At",
                "Goal",
                "Diet Preference",
                "Equipment",
                "Workouts / Week",
                "Age",
                "Sex",
                "Height (cm)",
                "Weight (kg)",
                "Activity Level",
                "Injuries / Notes",
                "BMR",
                "TDEE",
                "Goal Calories",
                "Protein (g)",
                "Carbs (g)",
                "Fat (g)",
                "Summary",
                "Workout Split",
                "Workout Days (text)",
                "Diet Meals (text)",
                "Cautions",
                "Plan JSON",
            ]
            rows = []
            for plan in items:
                body = plan.body_snapshot or {}
                health = plan.health_targets or {}
                from members.utils.plan_export import normalize_plan_content

                content = normalize_plan_content(plan.plan_json or {})
                workout = content.get('workout') or {}
                diet = content.get('diet') or {}

                created = plan.created_at
                if hasattr(created, 'tzinfo') and created and created.tzinfo:
                    created = timezone.localtime(created).replace(tzinfo=None)
                emailed = plan.emailed_at
                if hasattr(emailed, 'tzinfo') and emailed and emailed.tzinfo:
                    emailed = timezone.localtime(emailed).replace(tzinfo=None)

                day_lines = []
                for session in workout.get('sessions') or []:
                    if not isinstance(session, dict):
                        continue
                    label = session.get('day_label') or session.get('focus') or 'Session'
                    ex_bits = []
                    for ex in session.get('exercises') or []:
                        if not isinstance(ex, dict):
                            continue
                        name = ex.get('name') or ''
                        sets = ex.get('sets')
                        reps = ex.get('reps') or ''
                        if name:
                            ex_bits.append(f"{name} {sets}x{reps}".strip())
                    day_lines.append(f"{label}: " + ('; '.join(ex_bits) if ex_bits else '-'))

                meal_lines = []
                for meal in diet.get('meal_plan') or []:
                    if not isinstance(meal, dict):
                        meal_lines.append(str(meal))
                        continue
                    title = meal.get('meal') or 'Meal'
                    items_txt = '; '.join(str(i) for i in (meal.get('items') or []) if i)
                    meal_lines.append(f"{title}: {items_txt}" if items_txt else title)

                cautions = content.get('cautions') or []
                if isinstance(cautions, list):
                    cautions_txt = ' | '.join(str(c) for c in cautions)
                else:
                    cautions_txt = str(cautions)

                try:
                    plan_json_txt = json.dumps(content, ensure_ascii=False)
                except Exception:
                    plan_json_txt = str(content)

                created_by = ''
                if plan.created_by_id:
                    created_by = getattr(plan.created_by, 'username', '') or str(plan.created_by_id)

                rows.append([
                    plan.pk,
                    plan.member.reg_no,
                    plan.member.name,
                    created,
                    created_by,
                    emailed or '',
                    body.get('goal') or health.get('goal') or '',
                    body.get('diet_preference') or '',
                    body.get('equipment') or '',
                    body.get('workouts_per_week') or '',
                    body.get('age') or '',
                    body.get('sex') or '',
                    body.get('height_cm') or '',
                    body.get('weight_kg') or '',
                    body.get('activity_level') or '',
                    body.get('injuries_notes') or '',
                    health.get('bmr') or '',
                    health.get('tdee') or '',
                    plan.calories or health.get('calories') or '',
                    plan.protein_g or health.get('protein_g') or '',
                    plan.carbs_g or health.get('carbs_g') or '',
                    plan.fat_g or health.get('fat_g') or '',
                    content.get('summary') or '',
                    workout.get('split_name') or '',
                    '\n'.join(day_lines),
                    '\n'.join(meal_lines),
                    cautions_txt,
                    plan_json_txt,
                ])
            _populate_sheet(ws, headers, rows, date_cols=[4, 6])

    # ---- Referral rewards history ----
    if all_members:
        rewards = (
            MemberReferralReward.objects
            .select_related('referred_member', 'referrer', 'applied_by')
            .order_by('-applied_at')
        )
        items = list(rewards)
        if items:
            ws = wb.create_sheet(title="Referrals")
            headers = [
                "Reward ID",
                "Referred REG No",
                "Referred Name",
                "Referrer REG No",
                "Referrer Name",
                "Status",
                "Extensions",
                "Notes",
                "Applied By",
                "Applied At",
            ]
            rows = []
            for reward in items:
                applied = reward.applied_at
                if hasattr(applied, 'tzinfo') and applied and applied.tzinfo:
                    applied = timezone.localtime(applied).replace(tzinfo=None)
                ext_txt = ''
                if reward.extensions:
                    bits = []
                    for e in reward.extensions:
                        bits.append(
                            f"{e.get('program_type')}: {e.get('old_end')} → {e.get('new_end')}"
                        )
                    ext_txt = '; '.join(bits)
                rows.append([
                    reward.pk,
                    reward.referred_member.reg_no,
                    reward.referred_member.name,
                    reward.referrer.reg_no,
                    reward.referrer.name,
                    reward.get_status_display(),
                    ext_txt,
                    reward.notes or '',
                    reward.applied_by.username if reward.applied_by_id else '',
                    applied,
                ])
            _populate_sheet(ws, headers, rows, date_cols=[10])

    if all_attendance or all_members:
        att_qs = (
            _attendance
            .select_related('member', 'marked_by')
            .order_by('-date', 'member__name')
        )
        if member_ids:
            att_qs = att_qs.filter(member_id__in=member_ids)
        if att_qs.exists() or all_attendance:
            ws = wb.create_sheet(title="Attendance")
            headers = [
                "Date",
                "REG No",
                "Name",
                "Status",
                "Marked By",
                "Marked At",
                "Notes",
            ]
            rows = []
            for rec in att_qs.iterator(chunk_size=500):
                marked_at = rec.marked_at
                if marked_at and getattr(marked_at, 'tzinfo', None):
                    marked_at = marked_at.replace(tzinfo=None)
                rows.append([
                    rec.date,
                    rec.member.reg_no if rec.member_id else '',
                    rec.member.name if rec.member_id else '',
                    rec.get_status_display(),
                    rec.marked_by.username if rec.marked_by_id else '',
                    marked_at,
                    rec.notes or '',
                ])
            _populate_sheet(ws, headers, rows, date_cols=[1, 6])

    if not wb.sheetnames:
        ws = wb.create_sheet(title="Summary")
        ws.cell(row=1, column=1, value="No data available for the selected options.")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def email_excel_backup():
    recipients = set(get_backup_emails() or [])
    if not recipients:
        return False, "No admin emails configured."

    # Generate full export with payment info
    excel_buffer = generate_excel_file(
        all_members=True,
        all_renewals=True,
        all_pps=True,
        all_payments=True,
        include_payment_info_in_sheets=True,
        all_plans=True,
        all_attendance=True,
    )
    excel_buffer.seek(0)

    # Encrypt using msoffcrypto (optional dependency)
    encrypted = io.BytesIO()
    try:
        import msoffcrypto
        password = getattr(settings, 'EXCEL_PASSWORD', None)
        of = msoffcrypto.OfficeFile(excel_buffer)
        of.encrypt(password, outfile=encrypted)
        encrypted.seek(0)
        payload = encrypted.getvalue()
    except Exception:
        # Fallback to sending unencrypted buffer if encryption not available
        payload = excel_buffer.getvalue()

    from members.utils.mail import send_system_email_message
    subject = f"Gym Member Backup - {timezone.localtime(timezone.now()).strftime('%d-%m-%Y %H:%M:%S')}"
    body = "Attached is the Gym Member data backup."
    try:
        send_system_email_message(
            subject=subject,
            body=body,
            to=list(recipients),
            attachments=[
                (
                    'gym_members_export.xlsx',
                    payload,
                    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                )
            ],
        )
        return True, "Email sent successfully."
    except Exception as e:
        return False, f"Failed to send email: {e}"

import os
from django.core.mail import EmailMessage, send_mail
from django.conf import settings
from django.utils import timezone
from members.signals import EXCEL_FILE_PATH, update_excel_file # Import path and update function
from members.utils.email_helpers import get_admin_emails, get_backup_emails
import io
import datetime
import re
import msoffcrypto
import shutil
import logging
import sqlite3
import os
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import base64

logger = logging.getLogger(__name__)

# --- Database Encryption Utilities ---

def generate_key_from_password(password, salt=None):
    """
    Generate a Fernet key from a password using PBKDF2.
    
    Args:
        password: User password
        salt: Optional salt, will generate one if not provided
    
    Returns:
        tuple: (key, salt)
    """
    if salt is None:
        salt = os.urandom(16)
    
    password_bytes = password.encode('utf-8')
    
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000,
    )
    
    key = base64.urlsafe_b64encode(kdf.derive(password_bytes))
    return key, salt

def encrypt_database_with_sqlcipher(db_path, password, backup=True):
    """
    Encrypts an existing SQLite database using SQLCipher.
    
    Args:
        db_path: Path to the SQLite database file
        password: Password to encrypt the database with
        backup: Whether to create a backup of the original database
    
    Returns:
        bool: True if encryption was successful, False otherwise
    """
    try:
        # Ensure database exists
        if not os.path.exists(db_path):
            logger.error(f"Database file not found at {db_path}")
            return False
            
        # Create backup if requested
        if backup:
            backup_path = f"{db_path}.backup"
            shutil.copy2(db_path, backup_path)
            logger.info(f"Backup created at {backup_path}")
        
        # Connect to the plain database
        conn = sqlite3.connect(db_path)
        
        # Create a new encrypted database
        encrypted_path = f"{db_path}.encrypted"
        
        # Import here to avoid dependency issues when not using encryption
        from pysqlcipher3 import dbapi2 as sqlcipher
        
        # Connect to the new database file that will be encrypted
        encrypted_conn = sqlcipher.connect(encrypted_path)
        encrypted_conn.execute(f"PRAGMA key = '{password}'")
        
        # Copy all data to the encrypted database
        conn.backup(encrypted_conn)
        
        # Close connections
        conn.close()
        encrypted_conn.close()
        
        # Replace the original with the encrypted version
        os.remove(db_path)
        os.rename(encrypted_path, db_path)
        
        logger.info(f"Database successfully encrypted with SQLCipher: {db_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error encrypting database with SQLCipher: {str(e)}")
        return False

def encrypt_database(db_path, password, backup=True):
    """
    Encrypts an existing SQLite database using Python's cryptography.
    
    Args:
        db_path: Path to the SQLite database file
        password: Password to encrypt the database with
        backup: Whether to create a backup of the original database
    
    Returns:
        bool: True if encryption was successful, False otherwise
    """
    try:
        # Ensure database exists
        if not os.path.exists(db_path):
            logger.error(f"Database file not found at {db_path}")
            return False
            
        # Create backup if requested
        if backup:
            backup_path = f"{db_path}.backup"
            shutil.copy2(db_path, backup_path)
            logger.info(f"Backup created at {backup_path}")
        
        # Generate encryption key from password
        key, salt = generate_key_from_password(password)
        fernet = Fernet(key)
        
        # Read the database file
        with open(db_path, 'rb') as file:
            db_data = file.read()
            
        # Encrypt the data
        encrypted_data = fernet.encrypt(db_data)
        
        # Write the encrypted data back
        encrypted_path = f"{db_path}.enc"
        with open(encrypted_path, 'wb') as file:
            # Store salt at the beginning (16 bytes)
            file.write(salt)
            file.write(encrypted_data)
        
        # Replace the original with the encrypted version
        os.remove(db_path)
        os.rename(encrypted_path, db_path)
        
        logger.info(f"Database successfully encrypted: {db_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error encrypting database: {str(e)}")
        return False

def decrypt_database(db_path, password, output_path=None):
    """
    Decrypts an encrypted database.
    
    Args:
        db_path: Path to the encrypted database file
        password: Password to decrypt the database with
        output_path: Optional path to write the decrypted database to
    
    Returns:
        bool: True if decryption was successful, False otherwise
    """
    try:
        # If no output path specified, create a temporary one
        if output_path is None:
            output_path = f"{db_path}.decrypted"
            
        # Read the encrypted file
        with open(db_path, 'rb') as file:
            # Read the salt (first 16 bytes)
            salt = file.read(16)
            encrypted_data = file.read()
            
        # Generate key from password and salt
        key, _ = generate_key_from_password(password, salt)
        fernet = Fernet(key)
        
        # Decrypt the data
        try:
            decrypted_data = fernet.decrypt(encrypted_data)
        except Exception:
            logger.error("Decryption failed. Incorrect password or corrupted file.")
            return False
            
        # Write the decrypted data
        with open(output_path, 'wb') as file:
            file.write(decrypted_data)
            
        logger.info(f"Database successfully decrypted to: {output_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error decrypting database: {str(e)}")
        return False

def is_encrypted(db_path):
    """
    Check if a database is encrypted.
    
    Args:
        db_path: Path to the database file
    
    Returns:
        bool: True if the database appears to be encrypted, False otherwise
    """
    try:
        # Try to open with sqlite3 - if it fails, it might be encrypted
        import sqlite3
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master LIMIT 1")
        cursor.fetchone()
        conn.close()
        return False
    except sqlite3.DatabaseError:
        # If there's an error, check file size and other characteristics
        try:
            # Read the first 16 bytes (where we store salt)
            with open(db_path, 'rb') as file:
                header = file.read(16)
                
            # A valid encrypted file would have our salt
            if len(header) == 16:
                return True
                
            # It might be SQLCipher encrypted, let's try a different approach
            try:
                from pysqlcipher3 import dbapi2 as sqlcipher
                # Try with a dummy password - this should fail if it's encrypted
                conn = sqlcipher.connect(db_path)
                conn.execute("PRAGMA key = 'dummy_password'")
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master LIMIT 1")
                cursor.fetchone()
                conn.close()
                # If we got here, the database accepted our dummy password (unlikely)
                return True
            except:
                # If both failed, it's likely encrypted
                return True
        except:
            return False

