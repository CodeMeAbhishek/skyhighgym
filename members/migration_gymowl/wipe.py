"""Wipe SHG business/test data while preserving login users."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction

User = get_user_model()


def wipe_business_data(*, keep_crm_meta: bool = True) -> dict[str, int]:
    """Delete member/payment/CRM pipeline data. Keep auth users + roles."""
    from members.models import (
        ActivityLog,
        AttendanceRecord,
        AuditLog,
        Coupon,
        Device,
        DeviceCommandLog,
        DeviceUserMapping,
        Expense,
        Member,
        MemberBodyProfile,
        MemberMembership,
        MemberPlan,
        MemberReferralReward,
        MembershipFreezeEvent,
        MembershipPackage,
        PaymentAuditLog,
        PaymentHistory,
        PaymentInvoiceLine,
    )

    deleted: dict[str, int] = {}

    wipe_models = [
        AttendanceRecord,
        DeviceCommandLog,
        DeviceUserMapping,
        MemberReferralReward,
        MemberPlan,
        MemberBodyProfile,
        MembershipFreezeEvent,
        PaymentInvoiceLine,
        PaymentAuditLog,
        PaymentHistory,
        MemberMembership,
        ActivityLog,
        AuditLog,
        Expense,
        Coupon,
        Device,
        Member,
        MembershipPackage,
    ]

    with transaction.atomic():
        for model in wipe_models:
            count, _ = model.objects.all().delete()
            deleted[model.__name__] = count

        try:
            from crm.models import (
                CRMNote,
                Lead,
                LeadConversion,
                LeadFollowUp,
                LeadInteraction,
                LeadTask,
                TrialBooking,
                TrialSlot,
            )

            for model in (
                TrialBooking,
                TrialSlot,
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
            deleted['crm_error'] = str(exc)  # type: ignore[assignment]

        # Optionally keep LeadSource/LeadStatus seed rows (meta)
        if not keep_crm_meta:
            try:
                from crm.models import LeadSource, LeadStatus
                for model in (LeadSource, LeadStatus):
                    count, _ = model.objects.all().delete()
                    deleted[model.__name__] = count
            except Exception:
                pass

    deleted['users_preserved'] = User.objects.count()
    return deleted


def ledger_counts() -> dict[str, int]:
    from members.models import Member, MembershipPackage, PaymentHistory
    from crm.models import Lead, LeadFollowUp

    return {
        'members': Member.all_objects.count(),
        'payments': PaymentHistory.all_objects.count(),
        'packages': MembershipPackage.objects.count(),
        'leads': Lead.all_objects.count(),
        'follow_ups': LeadFollowUp.objects.count(),
        'users': User.objects.count(),
    }
