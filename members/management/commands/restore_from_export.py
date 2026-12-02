"""
Wipe member-related data (keep login users/roles) and restore from gym_members_export.xlsx.

Usage:
  python manage.py restore_from_export --path gym_members_export.xlsx --dry-run
  python manage.py restore_from_export --path gym_members_export.xlsx --yes
"""
from __future__ import annotations

import io
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from members.models import (
    ActivityLog,
    AttendanceRecord,
    AuditLog,
    Coupon,
    Device,
    DeviceUserMapping,
    Employee,
    Member,
    MemberBodyProfile,
    MemberMembership,
    MemberPlan,
    MemberReferralReward,
    MembershipPackage,
    PaymentAuditLog,
    PaymentHistory,
    PaymentInvoiceLine,
)

User = get_user_model()


def _blank(val) -> bool:
    if val is None:
        return True
    if isinstance(val, float):
        try:
            import math
            if math.isnan(val):
                return True
        except Exception:
            pass
    s = str(val).strip()
    return s == "" or s.lower() in {"nan", "none", "n/a"}


def _as_str(val) -> str | None:
    if _blank(val):
        return None
    return str(val).strip()


def _as_int(val) -> int | None:
    if _blank(val):
        return None
    try:
        return int(float(str(val).strip()))
    except (TypeError, ValueError):
        return None


def _as_decimal(val) -> Decimal | None:
    if _blank(val):
        return None
    try:
        return Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        return None


def _as_date(val) -> date | None:
    if _blank(val):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    raw = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _as_datetime(val):
    if _blank(val):
        return None
    if isinstance(val, datetime):
        dt = val
    else:
        dt = parse_datetime(str(val).strip())
        if dt is None:
            for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    dt = datetime.strptime(str(val).strip(), fmt)
                    break
                except ValueError:
                    continue
    if dt is None:
        return None
    if timezone.is_naive(dt) and getattr(settings, "USE_TZ", False):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _yes(val) -> bool:
    if isinstance(val, bool):
        return val
    s = (_as_str(val) or "").lower()
    return s in {"1", "true", "yes", "y"}


def _gender_from_notes(notes: str | None) -> str | None:
    if not notes:
        return None
    m = re.search(r"Imported gender:\s*([MFmf])\b", notes)
    if not m:
        return None
    return Member.GENDER_MALE if m.group(1).upper() == "M" else Member.GENDER_FEMALE


def _map_sex(val: str | None) -> str | None:
    s = (_as_str(val) or "").lower()
    if s.startswith("m"):
        return MemberBodyProfile.SEX_MALE
    if s.startswith("f"):
        return MemberBodyProfile.SEX_FEMALE
    return None


def _map_goal(val: str | None) -> str:
    s = (_as_str(val) or "").lower().replace(" ", "_")
    if "muscle" in s:
        return MemberBodyProfile.GOAL_MUSCLE
    if "fat" in s or "loss" in s:
        return MemberBodyProfile.GOAL_FAT_LOSS
    return MemberBodyProfile.GOAL_MAINTAIN


def _map_activity(val) -> int:
    if isinstance(val, (int, float)) and not _blank(val):
        n = int(val)
        return n if 1 <= n <= 5 else 3
    s = (_as_str(val) or "").lower()
    if "sedentary" in s:
        return 1
    if "light" in s:
        return 2
    if "very active" in s:
        return 5
    if "active" in s:
        return 4
    return 3


def _map_equipment(val: str | None) -> str:
    s = (_as_str(val) or "").lower()
    if "home" in s:
        return MemberBodyProfile.EQUIPMENT_HOME
    if "body" in s:
        return MemberBodyProfile.EQUIPMENT_BODYWEIGHT
    return MemberBodyProfile.EQUIPMENT_GYM


def _map_diet(val: str | None) -> str:
    s = (_as_str(val) or "").lower().replace(" ", "_")
    if s in {"veg", "vegetarian"} or "vegetarian" in s and "non" not in s:
        return MemberBodyProfile.DIET_VEG
    if "egg" in s:
        return MemberBodyProfile.DIET_EGG
    return MemberBodyProfile.DIET_NON_VEG


def _payment_type(val: str | None) -> str:
    s = (_as_str(val) or "GYM").upper().replace(" ", "_")
    aliases = {
        "PERSONAL_PROGRAMME": "PP",
        "PERSONAL_PROGRAM": "PP",
        "FREEZE_CHARGE": "FREEZE",
        "MEMBERSHIP_UPGRADE": "UPGRADE",
        "MEMBERSHIP_RESALE": "RESALE",
        "TRANSFER_FEE": "TRANSFER",
    }
    s = aliases.get(s, s)
    valid = {c[0] for c in PaymentHistory.PAYMENT_TYPE_CHOICES}
    return s if s in valid else "GYM"


def _tri_bool(val):
    """Return True/False/None for optional booleans in export sheets."""
    if _blank(val):
        return None
    if isinstance(val, bool):
        return val
    s = (_as_str(val) or "").lower()
    if s in {"1", "true", "yes", "y"}:
        return True
    if s in {"0", "false", "no", "n"}:
        return False
    return None


def _sheet_rows(wb, title: str) -> tuple[list[str], list[dict]]:
    if title not in wb.sheetnames:
        return [], []
    ws = wb[title]
    rows_iter = ws.iter_rows(values_only=True)
    header = next(rows_iter, None)
    if not header:
        return [], []
    cols = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(header)]
    out = []
    for row in rows_iter:
        if row is None or all(_blank(c) for c in row):
            continue
        out.append({cols[i]: row[i] if i < len(row) else None for i in range(len(cols))})
    return cols, out


def _reset_sqlite_pk(model):
    table = model._meta.db_table
    pk_col = model._meta.pk.column
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT MAX({pk_col}) FROM {table}")
        max_id = cursor.fetchone()[0] or 0
        cursor.execute("DELETE FROM sqlite_sequence WHERE name=%s", [table])
        if max_id:
            cursor.execute(
                "INSERT INTO sqlite_sequence(name, seq) VALUES (%s, %s)",
                [table, max_id],
            )


def _load_workbook(path: Path, password: str):
    import openpyxl

    data = path.read_bytes()
    try:
        import msoffcrypto

        bio = io.BytesIO(data)
        office = msoffcrypto.OfficeFile(bio)
        if office.is_encrypted():
            if not password:
                raise CommandError("Excel is password-protected but EXCEL_PASSWORD is empty.")
            office.load_key(password=password)
            unlocked = io.BytesIO()
            office.decrypt(unlocked)
            unlocked.seek(0)
            return openpyxl.load_workbook(unlocked, data_only=True)
    except ImportError:
        pass
    return openpyxl.load_workbook(path, data_only=True)


class Command(BaseCommand):
    help = "Delete member data (keep logins) and restore from gym_members_export.xlsx"

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default="gym_members_export.xlsx",
            help="Path to password-protected export workbook",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Parse export and report counts only",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Skip confirmation prompt",
        )
        parser.add_argument(
            "--keep-crm",
            action="store_true",
            help="Do not delete CRM leads/tasks (default: wipe CRM too)",
        )

    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        password = getattr(settings, "EXCEL_PASSWORD", "") or ""
        self.stdout.write(f"Reading {path} …")
        wb = _load_workbook(path, password)

        _, member_rows = _sheet_rows(wb, "Members DB")
        _, package_rows = _sheet_rows(wb, "Packages DB")
        _, coupon_rows = _sheet_rows(wb, "Coupons DB")
        _, employee_rows = _sheet_rows(wb, "Employees DB")
        _, membership_rows = _sheet_rows(wb, "Memberships DB")
        _, payment_rows = _sheet_rows(wb, "Payments DB")
        _, invoice_line_rows = _sheet_rows(wb, "Invoice Lines DB")
        _, device_map_rows = _sheet_rows(wb, "Device Mappings DB")
        _, body_rows = _sheet_rows(wb, "Body Profiles")
        _, plan_rows = _sheet_rows(wb, "Member Plans")
        wb.close()

        self.stdout.write(
            f"Export: members={len(member_rows)} packages={len(package_rows)} "
            f"coupons={len(coupon_rows)} employees={len(employee_rows)} "
            f"memberships={len(membership_rows)} payments={len(payment_rows)} "
            f"invoice_lines={len(invoice_line_rows)} device_maps={len(device_map_rows)} "
            f"body={len(body_rows)} plans={len(plan_rows)}"
        )
        self.stdout.write(
            f"Will KEEP login users ({User.objects.count()}), roles, permissions, SMTP/security settings."
        )

        if options["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry run — no DB changes."))
            return

        if not options["yes"]:
            confirm = input("Type YES to wipe member data and restore from export: ").strip()
            if confirm != "YES":
                raise CommandError("Aborted.")

        with transaction.atomic():
            deleted = self._wipe(keep_crm=options["keep_crm"])
            self.stdout.write("Deleted:")
            for name, count in deleted.items():
                self.stdout.write(f"  {name}: {count}")

            created = self._restore(
                member_rows,
                membership_rows,
                payment_rows,
                body_rows,
                plan_rows,
                package_rows=package_rows,
                coupon_rows=coupon_rows,
                employee_rows=employee_rows,
                invoice_line_rows=invoice_line_rows,
                device_map_rows=device_map_rows,
            )
            self.stdout.write(self.style.SUCCESS("Restored:"))
            for name, count in created.items():
                self.stdout.write(f"  {name}: {count}")

        self.stdout.write(self.style.SUCCESS("Done. Logins preserved."))

    def _wipe(self, *, keep_crm: bool) -> dict[str, int]:
        deleted: dict[str, int] = {}

        wipe_models = [
            AttendanceRecord,
            MemberReferralReward,
            MemberPlan,
            MemberBodyProfile,
            PaymentInvoiceLine,
            PaymentAuditLog,
            PaymentHistory,
            MemberMembership,
            DeviceUserMapping,
            ActivityLog,
            AuditLog,
            Member,
            # Packages / coupons / employees are upserted from export sheets when present.
        ]
        for model in wipe_models:
            count, _ = model.objects.all().delete()
            deleted[model.__name__] = count

        if not keep_crm:
            try:
                from crm.models import (
                    CRMNote,
                    Lead,
                    LeadConversion,
                    LeadFollowUp,
                    LeadInteraction,
                    LeadTask,
                )

                for model in (
                    LeadTask,
                    LeadFollowUp,
                    LeadInteraction,
                    LeadConversion,
                    CRMNote,
                    Lead,
                ):
                    count, _ = model.objects.all().delete()
                    deleted[model.__name__] = count
            except Exception as exc:
                self.stdout.write(self.style.WARNING(f"CRM wipe skipped: {exc}"))

        return deleted

    def _restore(
        self,
        member_rows,
        membership_rows,
        payment_rows,
        body_rows,
        plan_rows,
        *,
        package_rows=None,
        coupon_rows=None,
        employee_rows=None,
        invoice_line_rows=None,
        device_map_rows=None,
    ) -> dict[str, int]:
        package_rows = package_rows or []
        coupon_rows = coupon_rows or []
        employee_rows = employee_rows or []
        invoice_line_rows = invoice_line_rows or []
        device_map_rows = device_map_rows or []

        users_by_id = {u.pk: u for u in User.objects.all()}
        users_by_name = {u.username: u for u in User.objects.all()}

        # Packages catalogue (upsert by id)
        packages_by_id: dict[int, MembershipPackage] = {
            p.pk: p for p in MembershipPackage.objects.all()
        }
        for row in package_rows:
            pk = _as_int(row.get("id"))
            name = _as_str(row.get("name"))
            if not pk or not name:
                continue
            rack = _as_decimal(row.get("rack_rate")) or Decimal("0")
            base = _as_decimal(row.get("base_rate")) or rack
            defaults = {
                "name": name,
                "category": _as_str(row.get("category")) or MembershipPackage.CATEGORY_GENERAL,
                "duration_value": _as_int(row.get("duration_value")) or 1,
                "duration_unit": _as_str(row.get("duration_unit")) or MembershipPackage.UNIT_MONTHS,
                "session_limit": _as_int(row.get("session_limit")),
                "rack_rate": rack,
                "base_rate": base,
                "tax_rate_percent": _as_decimal(row.get("tax_rate_percent")) or Decimal("18.00"),
                "program_type": _as_str(row.get("program_type")) or "GP",
                "upgrade_grace_days": _as_int(row.get("upgrade_grace_days")) or 0,
                "is_active": _yes(row.get("is_active")) if not _blank(row.get("is_active")) else True,
                "sort_order": _as_int(row.get("sort_order")) or 100,
            }
            pkg, _ = MembershipPackage.objects.update_or_create(pk=pk, defaults=defaults)
            packages_by_id[pk] = pkg

        # Coupons catalogue
        coupons_by_id: dict[int, Coupon] = {c.pk: c for c in Coupon.objects.all()}
        coupons_by_code: dict[str, Coupon] = {
            (c.code or "").upper(): c for c in Coupon.objects.all()
        }
        for row in coupon_rows:
            pk = _as_int(row.get("id"))
            code = _as_str(row.get("code"))
            if not code:
                continue
            created_by = None
            cb_id = _as_int(row.get("created_by_id"))
            cb_name = _as_str(row.get("created_by_username"))
            if cb_id and cb_id in users_by_id:
                created_by = users_by_id[cb_id]
            elif cb_name and cb_name in users_by_name:
                created_by = users_by_name[cb_name]
            defaults = {
                "code": code,
                "description": _as_str(row.get("description")) or "",
                "discount_type": _as_str(row.get("discount_type")) or Coupon.DISCOUNT_FLAT,
                "value": _as_decimal(row.get("value")) or Decimal("0"),
                "max_redemptions": _as_int(row.get("max_redemptions")) or 1,
                "valid_until": _as_date(row.get("valid_until")) or timezone.now().date(),
                "status": _as_str(row.get("status")) or Coupon.STATUS_ACTIVE,
                "created_by": created_by,
            }
            if pk:
                coupon, _ = Coupon.objects.update_or_create(pk=pk, defaults=defaults)
            else:
                coupon, _ = Coupon.objects.update_or_create(code=code, defaults=defaults)
            coupons_by_id[coupon.pk] = coupon
            coupons_by_code[coupon.code.upper()] = coupon

        # Employees (upsert)
        employees_by_id: dict[int, Employee] = {e.pk: e for e in Employee.objects.all()}
        for row in employee_rows:
            pk = _as_int(row.get("id"))
            name = _as_str(row.get("name"))
            if not pk or not name:
                continue
            user = None
            uid = _as_int(row.get("user_id"))
            uname = _as_str(row.get("user_username"))
            if uid and uid in users_by_id:
                user = users_by_id[uid]
            elif uname and uname in users_by_name:
                user = users_by_name[uname]
            defaults = {
                "name": name,
                "phone": _as_str(row.get("phone")) or "",
                "email": _as_str(row.get("email")) or "",
                "job_role": _as_str(row.get("job_role")) or Employee.JOB_TRAINER,
                "activities": _as_str(row.get("activities")) or "",
                "is_active": _yes(row.get("is_active")) if not _blank(row.get("is_active")) else True,
                "user": user,
                "notes": _as_str(row.get("notes")) or "",
            }
            emp, _ = Employee.objects.update_or_create(pk=pk, defaults=defaults)
            employees_by_id[pk] = emp

        gender_by_member_id: dict[int, str] = {}
        for row in membership_rows:
            mid = _as_int(row.get("member_id"))
            g = _gender_from_notes(_as_str(row.get("notes")))
            if mid and g:
                gender_by_member_id[mid] = g

        # Pass 1: members without referred_by
        members_by_id: dict[int, Member] = {}
        members_by_reg: dict[str, Member] = {}
        for row in member_rows:
            pk = _as_int(row.get("id"))
            reg = _as_str(row.get("reg_no"))
            name = _as_str(row.get("name"))
            if not pk or not reg or not name:
                continue
            gender = _as_str(row.get("gender"))
            if gender:
                g = gender.lower()
                if g in {"m", "male"}:
                    gender = Member.GENDER_MALE
                elif g in {"f", "female"}:
                    gender = Member.GENDER_FEMALE
                elif g not in {
                    Member.GENDER_MALE,
                    Member.GENDER_FEMALE,
                    Member.GENDER_OTHER,
                    Member.GENDER_PREFER_NOT,
                }:
                    gender = gender_by_member_id.get(pk)
            else:
                gender = gender_by_member_id.get(pk)

            m = Member(
                pk=pk,
                reg_no=reg,
                name=name,
                first_name=_as_str(row.get("first_name")) or "",
                last_name=_as_str(row.get("last_name")) or "",
                phone=_as_str(row.get("phone")),
                client_id=_as_str(row.get("client_id")) or "",
                email=_as_str(row.get("email")),
                email_verified=_yes(row.get("email_verified")),
                email_verified_at=_as_datetime(row.get("email_verified_at")),
                gender=gender,
                dob=_as_date(row.get("dob")),
                aadhaar_number=_as_str(row.get("aadhaar_number")),
                has_aadhaar_card=_tri_bool(row.get("has_aadhaar_card")),
                blood_group=_as_str(row.get("blood_group")) or "",
                address=_as_str(row.get("address")) or "",
                emergency_contact_name=_as_str(row.get("emergency_contact_name")) or "",
                emergency_contact_number=_as_str(row.get("emergency_contact_number")) or "",
                marital_status=_as_str(row.get("marital_status")) or "",
                anniversary_date=_as_date(row.get("anniversary_date")),
                is_vaccinated=_tri_bool(row.get("is_vaccinated")),
                gstin=_as_str(row.get("gstin")) or "",
                firm_name=_as_str(row.get("firm_name")) or "",
                firm_employee_name=_as_str(row.get("firm_employee_name")) or "",
                firm_address=_as_str(row.get("firm_address")) or "",
                is_device_blocked=_yes(row.get("is_device_blocked")),
                photo_cloudinary_id=_as_str(row.get("photo_cloudinary_id")) or "",
            )
            m.save()
            members_by_id[pk] = m
            members_by_reg[reg] = m

        # Pass 2: referred_by links
        for row in member_rows:
            pk = _as_int(row.get("id"))
            m = members_by_id.get(pk) if pk else None
            if not m:
                continue
            ref_id = _as_int(row.get("referred_by_id"))
            ref_reg = _as_str(row.get("referred_by_reg_no"))
            ref = members_by_id.get(ref_id) if ref_id else None
            if ref is None and ref_reg:
                ref = members_by_reg.get(ref_reg)
            if ref and ref.pk != m.pk:
                m.referred_by = ref
                m.save(update_fields=["referred_by"])

        # Memberships
        memberships_by_id: dict[int, MemberMembership] = {}
        for row in membership_rows:
            pk = _as_int(row.get("id"))
            member_id = _as_int(row.get("member_id"))
            member = members_by_id.get(member_id) if member_id else None
            if member is None:
                reg = _as_str(row.get("member_reg_no"))
                member = members_by_reg.get(reg) if reg else None
            if not pk or not member:
                continue

            suspended_by = None
            sb_id = _as_int(row.get("suspended_by_id"))
            sb_name = _as_str(row.get("suspended_by_username"))
            if sb_id and sb_id in users_by_id:
                suspended_by = users_by_id[sb_id]
            elif sb_name and sb_name in users_by_name:
                suspended_by = users_by_name[sb_name]

            transferred_by = None
            tb_id = _as_int(row.get("transferred_by_id"))
            tb_name = _as_str(row.get("transferred_by_username"))
            if tb_id and tb_id in users_by_id:
                transferred_by = users_by_id[tb_id]
            elif tb_name and tb_name in users_by_name:
                transferred_by = users_by_name[tb_name]

            package_id = _as_int(row.get("package_id"))
            package = packages_by_id.get(package_id) if package_id else None
            trainer_id = _as_int(row.get("trainer_id"))
            trainer = employees_by_id.get(trainer_id) if trainer_id else None
            assigned_id = _as_int(row.get("assigned_trainer_id"))
            assigned = employees_by_id.get(assigned_id) if assigned_id else None

            mm = MemberMembership(
                pk=pk,
                member=member,
                package=package,
                trainer=trainer,
                assigned_trainer=assigned,
                membership_type=_as_str(row.get("membership_type")) or "Gym",
                plan=_as_str(row.get("plan")) or "Custom",
                program_type=_as_str(row.get("program_type")) or "GP",
                start_date=_as_date(row.get("start_date")),
                end_date=_as_date(row.get("end_date")),
                add_on_days=_as_int(row.get("add_on_days")) or 0,
                status=_as_str(row.get("status")) or MemberMembership.STATUS_ACTIVE,
                notes=_as_str(row.get("notes")) or "",
                is_suspended=_yes(row.get("is_suspended")),
                suspension_start_date=_as_date(row.get("suspension_start_date")),
                suspension_end_date=_as_date(row.get("suspension_end_date")),
                suspension_reason=_as_str(row.get("suspension_reason")) or "",
                suspended_by=suspended_by,
                suspended_at=_as_datetime(row.get("suspended_at")),
                freeze_count=_as_int(row.get("freeze_count")) or 0,
                freeze_pending=_yes(row.get("freeze_pending")),
                transferred_at=_as_datetime(row.get("transferred_at")),
                transferred_by=transferred_by,
            )
            mm.save()
            memberships_by_id[pk] = mm

        # Transfer member FKs (need both members present)
        for row in membership_rows:
            pk = _as_int(row.get("id"))
            mm = memberships_by_id.get(pk) if pk else None
            if not mm:
                continue
            to_id = _as_int(row.get("transferred_to_id"))
            from_id = _as_int(row.get("transferred_from_id"))
            to_reg = _as_str(row.get("transferred_to_reg_no"))
            from_reg = _as_str(row.get("transferred_from_reg_no"))
            changed = False
            if to_id or to_reg:
                mm.transferred_to = members_by_id.get(to_id) or members_by_reg.get(to_reg or "")
                changed = True
            if from_id or from_reg:
                mm.transferred_from = members_by_id.get(from_id) or members_by_reg.get(from_reg or "")
                changed = True
            if changed:
                mm.save(update_fields=["transferred_to", "transferred_from"])

        # Payments (without refers_to first)
        payments_by_id: dict[int, PaymentHistory] = {}
        for row in payment_rows:
            pk = _as_int(row.get("id"))
            member_id = _as_int(row.get("member_id"))
            member = members_by_id.get(member_id) if member_id else None
            if member is None:
                reg = _as_str(row.get("member_reg_no"))
                member = members_by_reg.get(reg) if reg else None
            if not pk or not member:
                continue
            period_id = _as_int(row.get("period_id"))
            period = memberships_by_id.get(period_id) if period_id else None
            amount = _as_decimal(row.get("amount"))
            if amount is None:
                amount = Decimal("0")

            coupon = None
            coupon_id = _as_int(row.get("coupon_id"))
            coupon_code = _as_str(row.get("coupon_code")) or ""
            if coupon_id and coupon_id in coupons_by_id:
                coupon = coupons_by_id[coupon_id]
            elif coupon_code and coupon_code.upper() in coupons_by_code:
                coupon = coupons_by_code[coupon_code.upper()]

            apply_taxes = True if _blank(row.get("apply_taxes")) else _yes(row.get("apply_taxes"))
            generate_invoice = (
                True if _blank(row.get("generate_invoice")) else _yes(row.get("generate_invoice"))
            )

            created_by = None
            cb_id = _as_int(row.get("created_by_id"))
            cb_name = _as_str(row.get("created_by_username"))
            if cb_id and cb_id in users_by_id:
                created_by = users_by_id[cb_id]
            elif cb_name and cb_name in users_by_name:
                created_by = users_by_name[cb_name]

            p = PaymentHistory(
                pk=pk,
                member=member,
                period=period,
                payment_date=_as_date(row.get("payment_date")) or timezone.now().date(),
                invoice_date=_as_date(row.get("invoice_date")),
                amount=amount,
                rem_amount=_as_decimal(row.get("rem_amount")),
                rem_amount_due_date=_as_date(row.get("rem_amount_due_date")),
                discount_amount=_as_decimal(row.get("discount_amount")),
                surcharge_amount=_as_decimal(row.get("surcharge_amount")),
                cgst_amount=_as_decimal(row.get("cgst_amount")),
                sgst_amount=_as_decimal(row.get("sgst_amount")),
                apply_taxes=apply_taxes,
                generate_invoice=generate_invoice,
                invoice_number=_as_str(row.get("invoice_number")) or "",
                payment_type=_payment_type(row.get("payment_type")),
                payment_method=_as_str(row.get("payment_method")) or "",
                transaction_id=_as_str(row.get("transaction_id")) or "",
                bank_name=_as_str(row.get("bank_name")) or "",
                cheque_number=_as_str(row.get("cheque_number")) or "",
                approve_code=_as_str(row.get("approve_code")) or "",
                card_type=_as_str(row.get("card_type")) or "",
                upi_or_ref=_as_str(row.get("upi_or_ref")) or "",
                coupon=coupon,
                coupon_code=coupon_code or (coupon.code if coupon else ""),
                created_by=created_by,
                notes=_as_str(row.get("notes")) or "",
            )
            p.save()
            payments_by_id[pk] = p

        for row in payment_rows:
            pk = _as_int(row.get("id"))
            p = payments_by_id.get(pk) if pk else None
            ref_id = _as_int(row.get("refers_to_id"))
            if p and ref_id and ref_id in payments_by_id:
                p.refers_to = payments_by_id[ref_id]
                p.save(update_fields=["refers_to"])

        # Invoice lines
        invoice_line_count = 0
        for row in invoice_line_rows:
            payment_id = _as_int(row.get("payment_id"))
            payment = payments_by_id.get(payment_id) if payment_id else None
            if not payment:
                continue
            period_id = _as_int(row.get("period_id"))
            package_id = _as_int(row.get("package_id"))
            line_pk = _as_int(row.get("id"))
            line = PaymentInvoiceLine(
                payment=payment,
                period=memberships_by_id.get(period_id) if period_id else None,
                package=packages_by_id.get(package_id) if package_id else None,
                line_no=_as_int(row.get("line_no")) or 1,
                plan_name=_as_str(row.get("plan_name")) or "",
                program_type=_as_str(row.get("program_type")) or "",
                program_label=_as_str(row.get("program_label")) or "",
                duration_label=_as_str(row.get("duration_label")) or "",
                sessions=_as_int(row.get("sessions")),
                start_date=_as_date(row.get("start_date")),
                end_date=_as_date(row.get("end_date")),
                amount=_as_decimal(row.get("amount")) or Decimal("0"),
            )
            if line_pk:
                line.pk = line_pk
            line.save()
            invoice_line_count += 1

        # Device mappings
        devices_by_id = {d.pk: d for d in Device.objects.all()}
        devices_by_serial = {d.serial_number: d for d in Device.objects.all()}
        device_map_count = 0
        for row in device_map_rows:
            pin = _as_str(row.get("device_user_id"))
            if not pin:
                continue
            member_id = _as_int(row.get("member_id"))
            member = members_by_id.get(member_id) if member_id else None
            if member is None:
                reg = _as_str(row.get("member_reg_no"))
                member = members_by_reg.get(reg) if reg else None
            device = None
            device_id = _as_int(row.get("device_id"))
            serial = _as_str(row.get("device_serial"))
            if device_id and device_id in devices_by_id:
                device = devices_by_id[device_id]
            elif serial and serial in devices_by_serial:
                device = devices_by_serial[serial]
            linked_by = None
            lb_id = _as_int(row.get("linked_by_id"))
            lb_name = _as_str(row.get("linked_by_username"))
            if lb_id and lb_id in users_by_id:
                linked_by = users_by_id[lb_id]
            elif lb_name and lb_name in users_by_name:
                linked_by = users_by_name[lb_name]
            dum_pk = _as_int(row.get("id"))
            dum = DeviceUserMapping(
                device=device,
                member=member,
                device_user_id=pin,
                mapping_source=_as_str(row.get("mapping_source")) or DeviceUserMapping.SOURCE_MIGRATION,
                is_active=_yes(row.get("is_active")) if not _blank(row.get("is_active")) else True,
                linked_by=linked_by,
                linked_at=_as_datetime(row.get("linked_at")),
            )
            if dum_pk:
                dum.pk = dum_pk
            dum.save()
            device_map_count += 1

        # Body profiles
        body_count = 0
        for row in body_rows:
            reg = _as_str(row.get("Member REG No"))
            member = members_by_reg.get(reg) if reg else None
            if not member:
                continue
            sex = _map_sex(row.get("Sex"))
            age = _as_int(row.get("Age"))
            height = _as_decimal(row.get("Height (cm)"))
            weight = _as_decimal(row.get("Weight (kg)"))
            if not sex or not age or height is None or weight is None:
                continue
            MemberBodyProfile.objects.update_or_create(
                member=member,
                defaults={
                    "age": age,
                    "sex": sex,
                    "height_cm": height,
                    "weight_kg": weight,
                    "goal": _map_goal(row.get("Goal")),
                    "activity_level": _map_activity(row.get("Activity Level")),
                    "workouts_per_week": _as_int(row.get("Workouts / Week")) or 4,
                    "equipment": _map_equipment(row.get("Equipment")),
                    "diet_preference": _map_diet(row.get("Diet Preference")),
                    "injuries_notes": _as_str(row.get("Injuries / Notes")) or "",
                },
            )
            body_count += 1

        # Member plans
        plan_count = 0
        for row in plan_rows:
            reg = _as_str(row.get("Member REG No"))
            member = members_by_reg.get(reg) if reg else None
            if not member:
                continue
            plan_json_raw = row.get("Plan JSON")
            plan_json = {}
            if not _blank(plan_json_raw):
                try:
                    plan_json = json.loads(plan_json_raw) if isinstance(plan_json_raw, str) else plan_json_raw
                except Exception:
                    plan_json = {"raw": str(plan_json_raw)}

            created_by = None
            by_name = _as_str(row.get("Created By"))
            if by_name and by_name in users_by_name:
                created_by = users_by_name[by_name]

            body_snapshot = {
                "goal": _as_str(row.get("Goal")) or "",
                "diet_preference": _as_str(row.get("Diet Preference")) or "",
                "equipment": _as_str(row.get("Equipment")) or "",
                "workouts_per_week": _as_int(row.get("Workouts / Week")),
                "age": _as_int(row.get("Age")),
                "sex": _as_str(row.get("Sex")) or "",
                "height_cm": str(row.get("Height (cm)")) if not _blank(row.get("Height (cm)")) else "",
                "weight_kg": str(row.get("Weight (kg)")) if not _blank(row.get("Weight (kg)")) else "",
                "activity_level": _as_str(row.get("Activity Level")) or "",
                "injuries_notes": _as_str(row.get("Injuries / Notes")) or "",
            }
            health_targets = {
                "bmr": row.get("BMR"),
                "tdee": row.get("TDEE"),
                "goal_calories": row.get("Goal Calories"),
                "protein_g": row.get("Protein (g)"),
                "carbs_g": row.get("Carbs (g)"),
                "fat_g": row.get("Fat (g)"),
                "summary": _as_str(row.get("Summary")) or "",
                "workout_split": _as_str(row.get("Workout Split")) or "",
                "cautions": _as_str(row.get("Cautions")) or "",
            }
            pk = _as_int(row.get("Plan ID"))
            plan = MemberPlan(
                member=member,
                body_snapshot=body_snapshot,
                health_targets=health_targets,
                plan_json=plan_json if isinstance(plan_json, dict) else {"data": plan_json},
                calories=_as_int(row.get("Goal Calories")),
                protein_g=_as_int(row.get("Protein (g)")),
                carbs_g=_as_int(row.get("Carbs (g)")),
                fat_g=_as_int(row.get("Fat (g)")),
                created_by=created_by,
                emailed_at=_as_datetime(row.get("Emailed At")),
            )
            if pk:
                plan.pk = pk
            plan.save()
            # Preserve created_at if present
            created_at = _as_datetime(row.get("Created At"))
            if created_at:
                MemberPlan.objects.filter(pk=plan.pk).update(created_at=created_at)
            plan_count += 1

        for model in (
            MembershipPackage,
            Coupon,
            Employee,
            Member,
            MemberMembership,
            PaymentHistory,
            PaymentInvoiceLine,
            DeviceUserMapping,
            MemberPlan,
        ):
            try:
                _reset_sqlite_pk(model)
            except Exception:
                pass

        return {
            "MembershipPackage": len(package_rows),
            "Coupon": len(coupon_rows),
            "Employee": len(employee_rows),
            "Member": len(members_by_id),
            "MemberMembership": len(memberships_by_id),
            "PaymentHistory": len(payments_by_id),
            "PaymentInvoiceLine": invoice_line_count,
            "DeviceUserMapping": device_map_count,
            "MemberBodyProfile": body_count,
            "MemberPlan": plan_count,
        }
