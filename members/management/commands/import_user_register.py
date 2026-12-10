"""
Import client User_Register Excel into Member / MemberMembership / PaymentHistory.

Usage:
  python manage.py import_user_register --path "User_Register (2) (1).xlsx" --dry-run
  python manage.py import_user_register --path "User_Register (2) (1).xlsx"
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
from dateutil.relativedelta import relativedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from members.models import Member, MemberMembership, PaymentHistory

TERM_TO_PLAN = {
    1: "Monthly",
    3: "Quarterly",
    12: "Annual",
}


def _blank(val) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and pd.isna(val):
        return True
    s = str(val).strip()
    return s == "" or s.lower() == "nan"


def _as_str(val) -> str | None:
    if _blank(val):
        return None
    return str(val).strip()


def _digits(val) -> str | None:
    if _blank(val):
        return None
    return "".join(ch for ch in str(val) if ch.isdigit()) or None


def _parse_int(val) -> int | None:
    if _blank(val):
        return None
    try:
        return int(float(str(val).strip()))
    except (TypeError, ValueError):
        return None


def _parse_decimal(val) -> Decimal | None:
    if _blank(val):
        return None
    try:
        return Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        return None


def _parse_date(raw) -> tuple[date | None, str | None, str | None]:
    """
    Returns (date_or_none, raw_display, error_or_none).
    """
    if _blank(raw):
        return None, None, "empty"
    if isinstance(raw, datetime):
        return raw.date(), raw.date().isoformat(), None
    if isinstance(raw, date):
        return raw, raw.isoformat(), None
    if isinstance(raw, pd.Timestamp):
        if pd.isna(raw):
            return None, None, "empty"
        return raw.date(), raw.date().isoformat(), None

    raw_str = str(raw).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d-%m-%y",
        "%d/%m/%y",
    ):
        try:
            dt = datetime.strptime(raw_str, fmt).date()
            return dt, dt.isoformat(), None
        except ValueError:
            continue
    try:
        ts = pd.to_datetime(raw_str, dayfirst=True, errors="raise")
        dt = ts.date()
        return dt, dt.isoformat(), None
    except Exception:
        return None, raw_str, f"unparseable:{raw_str}"


def _fix_email(email: str | None) -> tuple[str | None, list[str]]:
    warnings: list[str] = []
    if not email:
        return None, warnings
    fixed = email.strip()
    if fixed.lower().endswith("@gmailcom"):
        fixed = fixed[:-9] + "@gmail.com"
        warnings.append(f"email fixed: {email} -> {fixed}")
    if "@" not in fixed or "." not in fixed.split("@")[-1]:
        warnings.append(f"email still invalid, storing blank: {fixed}")
        return None, warnings
    return fixed, warnings


def _plan_for_term(term: int | None) -> str:
    if term is None:
        return "Custom"
    return TERM_TO_PLAN.get(term, "Custom")


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month)


class Command(BaseCommand):
    help = "Import User_Register.xlsx (User Data sheet) into members DB."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default="User_Register (2) (1).xlsx",
            help="Path to User_Register Excel file",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Parse and report only; no DB writes",
        )
        parser.add_argument(
            "--sheet",
            default="User Data",
            help="Sheet name to import (default: User Data)",
        )

    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.is_file():
            raise CommandError(f"File not found: {path.resolve()}")

        dry_run = options["dry_run"]
        sheet = options["sheet"]

        df = pd.read_excel(path, sheet_name=sheet, dtype=object)
        df.columns = [str(c).strip() for c in df.columns]
        required = [
            "SR NO",
            "NAME",
            "MOBILE NO",
            "TERM",
            "START DATE",
            "END DATE",
            "Email",
            "amount",
            "Pending",
            "Aadhaar",
            "gender",
        ]
        missing_cols = [c for c in required if c not in df.columns]
        if missing_cols:
            raise CommandError(f"Missing columns: {missing_cols}. Found: {list(df.columns)}")

        rows = [self._prepare_row(i, row) for i, row in df.iterrows()]

        self._print_smoke_report(rows, dry_run=dry_run)

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry-run only — no database changes."))
            return

        created = self._commit(rows)
        self.stdout.write(
            self.style.SUCCESS(
                f"Import done: members={created['members']} "
                f"memberships={created['memberships']} payments={created['payments']} "
                f"updated={created['updated']} skipped={created['skipped']}"
            )
        )

    def _prepare_row(self, idx: int, row) -> dict:
        excel_row = idx + 2
        warnings: list[str] = []
        sr = _parse_int(row.get("SR NO"))
        name = _as_str(row.get("NAME"))
        phone = _digits(row.get("MOBILE NO"))
        if phone and len(phone) > 10 and phone.startswith("91"):
            phone = phone[-10:]
        if phone and len(phone) != 10:
            warnings.append(f"bad phone length ({phone}); storing blank")
            phone = None
        if not phone:
            warnings.append("missing phone")

        term = _parse_int(row.get("TERM"))
        start, start_raw, start_err = _parse_date(row.get("START DATE"))
        end, end_raw, end_err = _parse_date(row.get("END DATE"))
        if start_err and start_err != "empty":
            warnings.append(f"start date {start_err}")
        if end_err and end_err != "empty":
            warnings.append(f"end date {end_err}")

        email, email_warnings = _fix_email(_as_str(row.get("Email")))
        warnings.extend(email_warnings)

        amount = _parse_decimal(row.get("amount"))
        pending = _parse_decimal(row.get("Pending"))

        aadhaar_raw = _digits(row.get("Aadhaar"))
        aadhaar = None
        if aadhaar_raw:
            if len(aadhaar_raw) == 12:
                aadhaar = aadhaar_raw
            else:
                warnings.append(f"aadhaar skipped (len={len(aadhaar_raw)}): {aadhaar_raw}")

        gender_raw = (_as_str(row.get("gender")) or "").strip().upper()
        gender = None
        if gender_raw in ('M', 'MALE', 'MAN', 'BOY'):
            gender = Member.GENDER_MALE
        elif gender_raw in ('F', 'FEMALE', 'WOMAN', 'GIRL'):
            gender = Member.GENDER_FEMALE
        elif gender_raw in ('O', 'OTHER', 'NON-BINARY', 'NONBINARY', 'NB'):
            gender = Member.GENDER_OTHER
        elif gender_raw in ('P', 'PREFER NOT', 'PREFER NOT TO SAY', 'NA', 'N/A', 'UNSPECIFIED'):
            gender = Member.GENDER_PREFER_NOT
        elif gender_raw:
            warnings.append(f"gender skipped (unrecognized): {gender_raw}")

        reg_no = f"A{sr}" if sr is not None else None
        if not reg_no or not name:
            return {
                "excel_row": excel_row,
                "ok": False,
                "mode": "skip",
                "warnings": warnings + ["missing SR NO or NAME"],
                "reg_no": reg_no,
                "name": name,
            }

        # Incomplete: no term / no amount / same-day invalid range
        incomplete = term is None or amount is None
        if start and end and end <= start:
            incomplete = True
            warnings.append(f"invalid date range {start} -> {end}")

        derived_end = False
        if not incomplete:
            if end is None and start and term:
                end = start + relativedelta(months=term)
                derived_end = True
                warnings.append(f"end derived from TERM={term} -> {end}")
            elif start and end and term is not None:
                months = _months_between(start, end)
                if months != term:
                    warnings.append(
                        f"TERM={term} vs calendar_months={months}; using sheet end date"
                    )

        note_parts = [
            "source=User_Register",
            f"excel_row={excel_row}",
            f"sr_no={sr}",
        ]
        if term is not None:
            note_parts.append(f"TERM_months={term}")
        if derived_end:
            note_parts.append("end_date_derived=true")
        if aadhaar_raw and not aadhaar:
            note_parts.append(f"aadhaar_raw={aadhaar_raw}")
        for w in warnings:
            note_parts.append(f"warn:{w}")

        mode = "member_only" if incomplete else "full"
        if incomplete:
            warnings.append("member-only (incomplete membership/payment data)")

        return {
            "excel_row": excel_row,
            "ok": True,
            "mode": mode,
            "warnings": warnings,
            "reg_no": reg_no,
            "name": name,
            "phone": phone,
            "email": email,
            "aadhaar": aadhaar,
            "gender": gender,
            "term": term,
            "plan": _plan_for_term(term),
            "start": start,
            "end": end,
            "amount": amount,
            "pending": pending,
            "notes": "; ".join(note_parts),
        }

    def _print_smoke_report(self, rows: list[dict], *, dry_run: bool):
        full = [r for r in rows if r.get("mode") == "full"]
        member_only = [r for r in rows if r.get("mode") == "member_only"]
        skipped = [r for r in rows if r.get("mode") == "skip"]
        warned = [r for r in rows if r.get("warnings")]

        label = "SMOKE / DRY-RUN" if dry_run else "PRE-COMMIT REPORT"
        self.stdout.write(self.style.NOTICE(f"=== {label} ==="))
        self.stdout.write(f"Total rows: {len(rows)}")
        self.stdout.write(f"  Full import (member+membership+payment): {len(full)}")
        self.stdout.write(f"  Member-only: {len(member_only)}")
        self.stdout.write(f"  Skip: {len(skipped)}")
        self.stdout.write(f"  Rows with warnings: {len(warned)}")

        for r in member_only + skipped:
            self.stdout.write(
                f"  [{r['mode']}] row {r['excel_row']} {r.get('reg_no')} {r.get('name')}: "
                f"{'; '.join(r.get('warnings') or [])}"
            )

        self.stdout.write("--- Warnings (all) ---")
        for r in warned:
            if r.get("mode") in ("member_only", "skip"):
                continue
            self.stdout.write(
                f"  [warn] row {r['excel_row']} {r['reg_no']} {r['name']}: "
                f"{'; '.join(r['warnings'])}"
            )

        # Sample first 3 full rows
        self.stdout.write("--- Sample full rows ---")
        for r in full[:3]:
            self.stdout.write(
                f"  {r['reg_no']} {r['name']} phone={r['phone']} "
                f"{r['start']}->{r['end']} plan={r['plan']} "
                f"amt={r['amount']} rem={r['pending']}"
            )

    @transaction.atomic
    def _commit(self, rows: list[dict]) -> dict:
        stats = {"members": 0, "memberships": 0, "payments": 0, "updated": 0, "skipped": 0}
        for r in rows:
            if not r.get("ok") or r.get("mode") == "skip":
                stats["skipped"] += 1
                continue

            member, created = Member.all_objects.get_or_create(
                reg_no=r["reg_no"],
                defaults={
                    "name": r["name"],
                    "phone": r["phone"],
                    "email": r["email"],
                    "aadhaar_number": r["aadhaar"],
                    "gender": r.get("gender"),
                },
            )
            if created:
                stats["members"] += 1
            else:
                changed = False
                if r["name"] and member.name != r["name"]:
                    member.name = r["name"]
                    changed = True
                if r["phone"] and member.phone != r["phone"]:
                    member.phone = r["phone"]
                    changed = True
                if r["email"] and member.email != r["email"]:
                    member.email = r["email"]
                    changed = True
                if r["aadhaar"] and member.aadhaar_number != r["aadhaar"]:
                    member.aadhaar_number = r["aadhaar"]
                    changed = True
                if r.get("gender") and member.gender != r["gender"]:
                    member.gender = r["gender"]
                    changed = True
                if changed:
                    member.save()
                    stats["updated"] += 1

            if r["mode"] == "member_only":
                # Ensure a lightweight note via a Custom membership only if dates allow;
                # otherwise leave member with no period.
                continue

            if not r["start"] or not r["end"] or r["end"] <= r["start"]:
                stats["skipped"] += 1
                self.stdout.write(
                    self.style.WARNING(
                        f"Skip membership for {r['reg_no']}: invalid dates "
                        f"{r['start']} -> {r['end']}"
                    )
                )
                continue

            # Avoid duplicate memberships on re-run for same start/end/type
            membership, m_created = MemberMembership.all_objects.get_or_create(
                member=member,
                membership_type="Gym",
                program_type="GP",
                start_date=r["start"],
                end_date=r["end"],
                defaults={
                    "plan": r["plan"],
                    "notes": r["notes"],
                },
            )
            if m_created:
                stats["memberships"] += 1
            elif r["notes"] and membership.notes != r["notes"]:
                membership.notes = r["notes"]
                membership.plan = r["plan"] or membership.plan
                membership.save(update_fields=["notes", "plan"])

            if r["amount"] is not None:
                existing_pay = PaymentHistory.all_objects.filter(
                    member=member,
                    period=membership,
                    payment_date=r["start"],
                    amount=r["amount"],
                    payment_type="GYM",
                ).first()
                if not existing_pay:
                    PaymentHistory.all_objects.create(
                        member=member,
                        period=membership,
                        payment_date=r["start"],
                        amount=r["amount"],
                        rem_amount=r["pending"],
                        payment_type="GYM",
                        notes=r["notes"],
                    )
                    stats["payments"] += 1

        return stats
