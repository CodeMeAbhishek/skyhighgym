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

from .models import Member, MemberMembership, PaymentHistory
from .utils.email_helpers import get_backup_emails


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
    dob = member.dob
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
    return [
        member.reg_no,   # 1
        member.name,     # 2
        phone,           # 3
        email,           # 4
        dob,             # 5
        duration,        # 6
        months,          # 7
        start_date,      # 8
        end_date,        # 9
        program_type,    # 10
        status,          # 11
        transferred_to.reg_no if transferred_to else '',
        transferred_from.reg_no if transferred_from else '',
        transferred_at,
        transfer_notes,
    ]


def generate_excel_file(all_members=False, member_ids=None, all_renewals=False, renewal_ids=None,
                        all_pps=False, pp_ids=None, all_payments=False, payment_ids=None,
                        include_payment_info_in_sheets=False):
    wb = Workbook()
    if 'Sheet' in wb.sheetnames:
        wb.remove(wb['Sheet'])

    base_headers = [
        "REG No",
        "Name",
        "Contact Phone",
        "Email",
        "Date of Birth",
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
        qs = Member.objects.all().prefetch_related('memberships', 'payments')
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
                    # ensure datetime fields are naive
                    if isinstance(row[7], datetime.datetime) and row[7].tzinfo:
                        row[7] = row[7].replace(tzinfo=None)
                    if isinstance(row[8], datetime.datetime) and row[8].tzinfo:
                        row[8] = row[8].replace(tzinfo=None)
                    if isinstance(row[14], datetime.datetime) and row[14].tzinfo:
                        row[14] = row[14].replace(tzinfo=None)
                    rows.append(row)
                # Dates: DOB (5), start (8), end (9), transferred_at (14)
                _populate_sheet(ws, base_headers, rows, date_cols=[5, 8, 9, 14])

    # ---- Renewals (list of gym membership periods) ----
    if all_renewals:
        rqs = (MemberMembership.objects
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
                    pay = PaymentHistory.objects.filter(member=r.member, payment_date=r.start_date, payment_type='GYM').first()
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
        pqs = (MemberMembership.objects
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
                    pay = PaymentHistory.objects.filter(member=pp.member, payment_date=pp.start_date, payment_type='PP').first()
                    row += [
                        _safe_number(pay.amount) if pay and pay.amount is not None else 'N/A',
                        _safe_number(pay.rem_amount) if pay and pay.rem_amount is not None else 'N/A',
                        _format_notes(pay.notes) if pay and pay.notes is not None else 'N/A',
                    ]
                rows.append(row)
            _populate_sheet(ws, headers, rows, date_cols=[4, 5])

    # ---- Payments ----
    if all_payments:
        pqs = PaymentHistory.objects.all().select_related('member').order_by('member__reg_no', '-payment_date')
        items = sorted(list(pqs), key=lambda p: _natural_sort_key(p.member.reg_no))
        ws = wb.create_sheet(title="Payment History")
        headers = ["Member REG No", "Member Name", "Payment Date", "Amount", "Remaining Amount", "Payment Type", "Duration", "Notes"]
        rows = []
        for p in items:
            # derive duration from the linked membership period if available
            if getattr(p, 'period', None):
                dur = _infer_duration_label(getattr(p.period, 'start_date', None), getattr(p.period, 'end_date', None), getattr(p.period, 'plan', None))
            else:
                dur = "N/A"
            pay_dt = p.payment_date
            if hasattr(pay_dt, 'tzinfo') and pay_dt and pay_dt.tzinfo:
                pay_dt = pay_dt.replace(tzinfo=None)
            rows.append([
                p.member.reg_no,
                p.member.name,
                pay_dt,
                _safe_number(p.amount) if p.amount is not None else 'N/A',
                _safe_number(p.rem_amount) if p.rem_amount is not None else 'N/A',
                p.get_payment_type_display(),
                dur,
                _format_notes(p.notes) if p.notes is not None else 'N/A',
            ])
        _populate_sheet(ws, headers, rows, date_cols=[3])

    # ---- Transfers ----
    transfers = MemberMembership.objects.filter(transferred_to__isnull=False)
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

    from django.core.mail import EmailMessage
    subject = f"Gym Member Backup - {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}"
    body = "Attached is the Gym Member data backup."
    email = EmailMessage(
        subject=subject,
        body=body,
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', settings.EMAIL_HOST_USER),
        to=list(recipients),
    )
    email.attach('gym_members_export.xlsx', payload, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    try:
        email.send(fail_silently=False)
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

