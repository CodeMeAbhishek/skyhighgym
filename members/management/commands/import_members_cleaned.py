import json
from datetime import datetime, date
from decimal import Decimal, InvalidOperation

import pandas as pd
from django.core.management.base import BaseCommand
from django.db import transaction, connection

from members.models import Member, MemberMembership, PaymentHistory


# Program type mapping per user instruction (case-sensitive kept in notes)
PROGRAM_MAP = {
    "GP": "GP",
    "GFP": "GP",
    "PP": "PP",
    "pp": "PP",
    "PT": "PP",
    "PFP": "PP",
    "PEP": "PP",
}


def _as_str(val):
    if pd.isna(val):
        return None
    return str(val).strip()


def _parse_date(raw):
    """
    Parse incoming date-like value to a date object using DD-MM-YYYY first.
    Returns (date_or_none, raw_string_or_none_if_none).
    Keeps raw if parsing fails so we can record it without data loss.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None, None

    # Excel timestamp to datetime, ignore NaT
    if isinstance(raw, (pd.Timestamp, datetime, date)):
        if pd.isna(raw):
            return None, None
        dt = raw.date() if isinstance(raw, datetime) else raw
        return dt, dt.strftime("%d-%m-%Y")

    raw_str = str(raw).strip()
    if not raw_str:
        return None, None

    # Accept multiple common patterns but require day-first
    patterns = [
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%d-%m-%y",
    ]
    for fmt in patterns:
        try:
            dt = datetime.strptime(raw_str, fmt).date()
            return dt, dt.strftime("%d-%m-%Y")
        except Exception:
            continue

    # Try pandas parser dayfirst without coercing NaT silently
    try:
        ts = pd.to_datetime(raw_str, dayfirst=True, errors="raise")
        dt = ts.date()
        return dt, dt.strftime("%d-%m-%Y")
    except Exception:
        return None, raw_str  # keep raw for notes


def _parse_decimal(raw):
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None, None
    raw_str = str(raw).strip()
    try:
        return Decimal(raw_str), raw_str
    except (InvalidOperation, ValueError):
        return None, raw_str


def _program_type(raw_value):
    val = _as_str(raw_value)
    mapped = PROGRAM_MAP.get(val)
    return mapped, val


def _notes(source_sheet, row_idx, raw_dict, extra=None):
    payload = {"sheet": source_sheet, "row_index": row_idx, "raw": raw_dict}
    if extra:
        payload.update(extra)
    try:
        return json.dumps(payload, ensure_ascii=False)
    except Exception:
        return str(payload)


class Command(BaseCommand):
    help = "Import members_cleaned.xlsx into Member/MemberMembership/PaymentHistory with zero data loss."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default="Data Cleaning/members_cleaned.xlsx",
            help="Path to members_cleaned.xlsx",
        )
        parser.add_argument(
            "--truncate",
            action="store_true",
            help="Delete existing member data (except auth tables) before import.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        path = options["path"]
        truncate = options["truncate"]

        constraints_disabled = connection.disable_constraint_checking()
        try:
            if truncate:
                self.stdout.write("Truncating existing member data...")
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM members_paymentauditlog") if self._table_exists(cursor, "members_paymentauditlog") else None
                    cursor.execute("DELETE FROM members_paymenthistory")
                    cursor.execute("DELETE FROM members_membermembership")
                    cursor.execute("DELETE FROM members_member")

            xl = pd.ExcelFile(path)
            sheets = xl.sheet_names
            self.stdout.write(f"Found sheets: {sheets}")

            primary_sheets = [
                "Numeric Series",
                "Aseries_org",
                "B Series",
                "Other Series",
            ]
            for sheet in primary_sheets:
                if sheet in sheets:
                    df = xl.parse(sheet)
                    self._import_primary_sheet(sheet, df)

            if "Renewals" in sheets:
                df = xl.parse("Renewals")
                self._import_renewals(df)

            self.stdout.write(self.style.SUCCESS("Import completed."))  # type: ignore[attr-defined]
        finally:
            if not constraints_disabled:
                connection.enable_constraint_checking()

    @staticmethod
    def _table_exists(cursor, table_name):
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=%s", [table_name])
        return cursor.fetchone() is not None

    def _get_member(self, reg_no, name, phone):
        member, created = Member.all_objects.get_or_create(reg_no=str(reg_no))
        if name and (not member.name or member.name != name):
            member.name = name
        if phone and (not member.phone or member.phone != phone):
            member.phone = phone
        member.save()
        return member

    def _import_primary_sheet(self, sheet, df):
        mapping = {
            "Numeric Series": {
                "reg": "REG NO",
                "name": "NAME",
                "phone": "CONTACT",
                "start": "START DATE",
                "end": "END DATE",
                "plan": "PACKAGE",
                "pay_date": "Payment DATE",
                "amount": "AMOUNT",
                "rem": "REM AMOUNT",
                "program": None,
            },
            "Aseries_org": {
                "reg": "REG No",
                "name": "Name",
                "phone": "Contact Info",
                "start": "Membership Start Date",
                "end": "Membership End Date",
                "plan": "Package",
                "program": "Program Type",
            },
            "B Series": {
                "reg": "REG NO.",
                "name": "NAME",
                "phone": "PHONE NO.",
                "start": "Start DATE",
                "end": "End Date",
                "plan": "PACKAGE",
                "program": None,
            },
            "Other Series": {
                "reg": "REG No",
                "name": "Name",
                "phone": "Contact Info",
                "start": "Membership Start Date",
                "end": "Membership End Date",
                "plan": "Duration",
                "program": "Program Type",
            },
        }.get(sheet)

        if not mapping:
            return

        for idx, row in df.iterrows():
            reg_no = _as_str(row.get(mapping["reg"]))
            if not reg_no:
                continue

            name = _as_str(row.get(mapping["name"]))
            phone = _as_str(row.get(mapping["phone"]))
            plan_raw = _as_str(row.get(mapping["plan"]))
            start_dt, start_raw = _parse_date(row.get(mapping["start"]))
            end_dt, end_raw = _parse_date(row.get(mapping["end"]))
            plan_value = plan_raw or "Custom"

            program_mapped, program_raw = _program_type(row.get(mapping["program"])) if mapping.get("program") else ("GP", None)

            member = self._get_member(reg_no, name, phone)

            notes = _notes(
                sheet,
                idx + 2,  # Excel row number (+2 for header)
                {
                    "plan": plan_raw,
                    "start_raw": start_raw,
                    "end_raw": end_raw,
                    "program_raw": program_raw,
                },
            )

            membership = MemberMembership.all_objects.create(
                member=member,
                membership_type="Gym",
                plan=plan_value,
                program_type=program_mapped or "GP",
                start_date=start_dt,
                end_date=end_dt,
                notes=notes,
            )

            # Create payment only for Numeric Series where payment columns exist
            if sheet == "Numeric Series":
                pay_dt, pay_raw = _parse_date(row.get(mapping["pay_date"]))
                amt, amt_raw = _parse_decimal(row.get(mapping["amount"]))
                rem, rem_raw = _parse_decimal(row.get(mapping["rem"]))
                pay_notes = _notes(
                    sheet,
                    idx + 2,
                    {
                        "payment_date_raw": pay_raw,
                        "amount_raw": amt_raw,
                        "rem_amount_raw": rem_raw,
                    },
                )
                PaymentHistory.all_objects.create(
                    member=member,
                    period=membership if pay_dt else None,
                    payment_date=pay_dt,
                    amount=amt,
                    rem_amount=rem,
                    payment_type="GYM",
                    notes=pay_notes,
                )

    def _import_renewals(self, df):
        for idx, row in df.iterrows():
            reg_no = _as_str(row.get("Reg No."))
            if not reg_no:
                continue

            name = _as_str(row.get("Name"))
            phone = _as_str(row.get("Phone"))
            plan_raw = _as_str(row.get("Package Raw"))
            plan_value = plan_raw or "Custom"
            start_dt, start_raw = _parse_date(row.get("Start Date"))
            end_dt, end_raw = _parse_date(row.get("End Date"))
            program_mapped, program_raw = _program_type(row.get("Program Type"))

            member = self._get_member(reg_no, name, phone)
            notes = _notes(
                "Renewals",
                idx + 2,
                {
                    "plan": plan_raw,
                    "start_raw": start_raw,
                    "end_raw": end_raw,
                    "program_raw": program_raw,
                    "months": row.get("Months"),
                    "days": row.get("Days"),
                },
            )

            MemberMembership.all_objects.create(
                member=member,
                membership_type="Gym",
                plan=plan_value,
                program_type=program_mapped or "GP",
                start_date=start_dt,
                end_date=end_dt,
                notes=notes,
            )

