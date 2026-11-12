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
    Member,
    MemberBodyProfile,
    MemberMembership,
    MemberPlan,
    MemberReferralReward,
    PaymentAuditLog,
    PaymentHistory,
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
    s = (_as_str(val) or "GYM").upper()
    if s in {"PP", "PERSONAL PROGRAMME", "PERSONAL PROGRAM"}:
        return "PP"
    return "GYM"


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
        _, membership_rows = _sheet_rows(wb, "Memberships DB")
        _, payment_rows = _sheet_rows(wb, "Payments DB")
        _, body_rows = _sheet_rows(wb, "Body Profiles")
        _, plan_rows = _sheet_rows(wb, "Member Plans")
        wb.close()

        self.stdout.write(
            f"Export: members={len(member_rows)} memberships={len(membership_rows)} "
            f"payments={len(payment_rows)} body={len(body_rows)} plans={len(plan_rows)}"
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
            PaymentAuditLog,
            PaymentHistory,
            MemberMembership,
            ActivityLog,
            AuditLog,
            Member,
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

    def _restore(self, member_rows, membership_rows, payment_rows, body_rows, plan_rows) -> dict[str, int]:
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
                phone=_as_str(row.get("phone")),
                email=_as_str(row.get("email")),
                gender=gender,
                dob=_as_date(row.get("dob")),
                aadhaar_number=_as_str(row.get("aadhaar_number")),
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
        users_by_id = {u.pk: u for u in User.objects.all()}
        users_by_name = {u.username: u for u in User.objects.all()}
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

            mm = MemberMembership(
                pk=pk,
                member=member,
                membership_type=_as_str(row.get("membership_type")) or "Gym",
                plan=_as_str(row.get("plan")) or "Custom",
                program_type=_as_str(row.get("program_type")) or "GP",
                start_date=_as_date(row.get("start_date")),
                end_date=_as_date(row.get("end_date")),
                notes=_as_str(row.get("notes")) or "",
                is_suspended=_yes(row.get("is_suspended")),
                suspension_start_date=_as_date(row.get("suspension_start_date")),
                suspension_end_date=_as_date(row.get("suspension_end_date")),
                suspension_reason=_as_str(row.get("suspension_reason")) or "",
                suspended_by=suspended_by,
                suspended_at=_as_datetime(row.get("suspended_at")),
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
            p = PaymentHistory(
                pk=pk,
                member=member,
                period=period,
                payment_date=_as_date(row.get("payment_date")) or timezone.now().date(),
                amount=amount,
                rem_amount=_as_decimal(row.get("rem_amount")),
                payment_type=_payment_type(row.get("payment_type")),
                payment_method=_as_str(row.get("payment_method")) or "",
                transaction_id=_as_str(row.get("transaction_id")) or "",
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

        for model in (Member, MemberMembership, PaymentHistory, MemberPlan):
            try:
                _reset_sqlite_pk(model)
            except Exception:
                pass

        return {
            "Member": len(members_by_id),
            "MemberMembership": len(memberships_by_id),
            "PaymentHistory": len(payments_by_id),
            "MemberBodyProfile": body_count,
            "MemberPlan": plan_count,
        }
