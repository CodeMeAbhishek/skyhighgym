"""Member profile rail sections (GymOWl parity, screen 45).

Every rail item is its own URL rendered inside the member profile shell by
``MemberDetailView``. This module owns the section registry, the per-section
context, and the small POST endpoints (notes, follow-ups, documents).
"""
from __future__ import annotations

import calendar
import logging
import os
from datetime import date, datetime, timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from members.enhanced_permissions import has_model_permission

logger = logging.getLogger(__name__)

# slug -> H1 title (order = rail order after Edit Profile / Memberships)
# Rail labels — matches GymOWl Member Profile menu (screenshot order).
PROFILE_SECTIONS = {
    'edit_profile': 'Edit Profile',
    'memberships': 'Memberships',
    'follow-ups': 'Follow Ups',
    'payments': 'Payment History',
    'report-card': 'Report Card',
    'workout': 'Workout Plan',
    'diet': 'Diet Plan',
    'documents': 'Documents',
    'attendance': 'Attendance',
    'biometric': 'Biometric',
    'notes': 'Notes',
}

# URL-backed panels only (edit_profile is a separate page).
PROFILE_PANEL_SECTIONS = {
    slug: title for slug, title in PROFILE_SECTIONS.items() if slug != 'edit_profile'
}

DOCUMENT_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}
DOCUMENT_MAX_BYTES = 2 * 1024 * 1024


def document_accept_attr() -> str:
    return ','.join(sorted(DOCUMENT_EXTENSIONS))


def document_hint_text() -> str:
    exts = ', '.join(sorted(ext.lstrip('.') for ext in DOCUMENT_EXTENSIONS))
    max_mb = DOCUMENT_MAX_BYTES // (1024 * 1024)
    return f'{exts} · max {max_mb} MB'


def document_type_labels() -> dict:
    from members.models import MemberDocument
    return dict(MemberDocument.TYPE_CHOICES)


def member_document_map(member) -> dict:
    """doc_type → MemberDocument for this member (Documents rail SSOT)."""
    from members.models import MemberDocument
    return {d.doc_type: d for d in MemberDocument.objects.filter(member=member)}


def ensure_legacy_files_in_document_slots(member, user=None) -> int:
    """
    Copy Member.aadhaar_document / vaccination_document into MemberDocument slots
    when the slot is empty. Keeps Edit Profile and Documents rail on one store.
    """
    from members.models import MemberDocument

    created = 0
    existing = member_document_map(member)
    legacy = (
        (MemberDocument.TYPE_AADHAAR, getattr(member, 'aadhaar_document', None)),
        (MemberDocument.TYPE_COVID, getattr(member, 'vaccination_document', None)),
    )
    for doc_type, field in legacy:
        slot = existing.get(doc_type)
        if slot and (slot.cloudinary_id or slot.file):
            continue
        if not field or not getattr(field, 'name', None):
            continue
        try:
            from django.core.files.base import ContentFile
            field.open('rb')
            try:
                payload = ContentFile(field.read(), name=os.path.basename(field.name))
            finally:
                field.close()
            _store_document(member, doc_type, payload, user)
            created += 1
        except Exception:
            logger.exception(
                'Could not promote legacy %s file into MemberDocument for member %s',
                doc_type,
                getattr(member, 'pk', None),
            )
    return created


def sync_uploaded_files_to_document_slots(member, cleaned, user) -> list:
    """
    After Edit Profile / registration saves Member FileFields, mirror new uploads
    into MemberDocument so the Documents rail is the single place staff re-check.
    """
    from members.models import MemberDocument

    synced = []
    mapping = (
        ('aadhaar_document', MemberDocument.TYPE_AADHAAR),
        ('vaccination_document', MemberDocument.TYPE_COVID),
    )
    for field_name, doc_type in mapping:
        uploaded = cleaned.get(field_name) if cleaned else None
        if not uploaded or not hasattr(uploaded, 'read'):
            continue
        try:
            uploaded.seek(0)
        except Exception:
            pass
        try:
            _store_document(member, doc_type, uploaded, user)
            synced.append(doc_type)
        except Exception:
            logger.exception(
                'Could not sync %s into MemberDocument for member %s',
                field_name,
                getattr(member, 'pk', None),
            )
    return synced


def section_url(member_pk: int, section: str) -> str:
    if section == 'memberships':
        return reverse('members:member_detail', kwargs={'pk': member_pk})
    return reverse('members:member_profile_section', kwargs={'pk': member_pk, 'section': section})


def resolve_section(section: str | None) -> str:
    section = section or 'memberships'
    if section not in PROFILE_PANEL_SECTIONS:
        raise Http404('Unknown profile section')
    return section


# ── Section context ────────────────────────────────────────────────────────────

def build_section_context(request, member, section: str, base_context: dict) -> dict:
    ctx = {
        'profile_section': section,
        'profile_title': PROFILE_PANEL_SECTIONS[section],
        'profile_section_titles': PROFILE_SECTIONS,
        'profile_section_urls': {
            slug: section_url(member.pk, slug) for slug in PROFILE_PANEL_SECTIONS
        },
    }
    builder = _BUILDERS.get(section)
    if builder:
        ctx.update(builder(request, member, base_context))
    return ctx


def _payments_context(request, member, base_context):
    rows = []
    outstanding = Decimal('0')
    for p in base_context.get('ordered_payments') or []:
        paid = p.amount or Decimal('0')
        balance = p.rem_amount or Decimal('0')
        if p.refers_to_id:
            status = 'REFUND'
        elif getattr(p, 'clears_payment_id', None):
            status = 'DUE PAID'
        elif balance > 0:
            status = 'PARTIAL'
            outstanding += balance
        else:
            status = 'PAID'
        linked_invoice = ''
        if getattr(p, 'clears_payment_id', None) and getattr(p, 'clears_payment', None):
            linked_invoice = (p.clears_payment.invoice_number or '').strip() or f'#{p.clears_payment_id}'
        rows.append({
            'payment': p,
            'total': paid + balance,
            'paid': paid,
            'balance': balance,
            'discount': p.discount_amount or Decimal('0'),
            'plan_type': p.get_payment_type_display(),
            'status': status,
            'linked_invoice': linked_invoice,
        })
    return {
        'payment_rows': rows,
        'payments_outstanding': outstanding,
        'member_outstanding_dues': outstanding,
    }


def _report_card_context(request, member, base_context):
    from members.models import MemberReportCard
    cards = MemberReportCard.objects.filter(member=member).order_by('-recorded_on', '-pk')
    return {'report_cards': list(cards)}


def _plans_context(kind):
    def _ctx(request, member, base_context):
        from members.models import MemberPlan
        plans = (
            MemberPlan.objects.filter(member=member, kind__in=[kind, MemberPlan.KIND_COMBINED])
            .select_related('created_by')
            .order_by('-created_at')
        )
        return {
            'member_plans': list(plans),
            'plan_kind': kind,
            'plan_kind_diet': MemberPlan.KIND_DIET,
            'plan_kind_workout': MemberPlan.KIND_WORKOUT,
        }
    return _ctx


def _documents_context(request, member, base_context):
    from members.models import MemberDocument
    existing = member_document_map(member)
    slots = [
        {'type': t, 'label': label, 'doc': existing.get(t), 'url': document_display_url(existing.get(t))}
        for t, label in MemberDocument.TYPE_CHOICES
    ]
    return {
        'document_slots': slots,
        'document_accept': document_accept_attr(),
        'document_hint': document_hint_text(),
    }


def _attendance_context(request, member, base_context):
    today = timezone.localdate()
    try:
        month = int(request.GET.get('month') or today.month)
        year = int(request.GET.get('year') or today.year)
        date(year, month, 1)
    except (TypeError, ValueError):
        month, year = today.month, today.year
    cal = build_month_attendance(member, year, month, today)
    years = list(range(min(year, today.year) - 4, today.year + 2))
    return {
        'attendance_month': cal,
        'attendance_month_choices': [(i, calendar.month_name[i]) for i in range(1, 13)],
        'attendance_year_choices': years,
    }


def _biometric_context(request, member, base_context):
    from members.models import DeviceCommandLog
    return {
        'biometric_commands': list(
            DeviceCommandLog.objects.filter(member=member).select_related('requested_by').order_by('-created_at')[:10]
        ),
        'can_change_member': has_model_permission(request.user, 'Member', 'change') or request.user.is_superuser,
    }


def _notes_context(request, member, base_context):
    return {'member_notes': list(member.profile_notes.select_related('created_by'))}


def _follow_ups_context(request, member, base_context):
    from members.models import Employee, MemberFollowUp
    follow_ups = (
        MemberFollowUp.objects.filter(member=member)
        .select_related('membership', 'membership__package', 'assigned_trainer', 'created_by')
    )
    return {
        'member_follow_ups': list(follow_ups),
        'follow_up_form': MemberFollowUpForm(member=member),
        'follow_up_kinds': MemberFollowUp.KIND_CHOICES,
        'follow_up_trainers': Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name'),
    }


def _plan_kinds():
    from members.models import MemberPlan
    return MemberPlan.KIND_WORKOUT, MemberPlan.KIND_DIET


_WORKOUT_KIND, _DIET_KIND = _plan_kinds()

_BUILDERS = {
    'payments': _payments_context,
    'report-card': _report_card_context,
    'workout': _plans_context(_WORKOUT_KIND),
    'diet': _plans_context(_DIET_KIND),
    'documents': _documents_context,
    'attendance': _attendance_context,
    'biometric': _biometric_context,
    'notes': _notes_context,
    'follow-ups': _follow_ups_context,
}


# ── Attendance month calendar ──────────────────────────────────────────────────

def build_month_attendance(member, year: int, month: int, today: date) -> dict:
    """GymOWl month calendar: present = check-in that day; absent = membership day with no check-in."""
    from members.models import AttendanceRecord

    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    present = set(
        AttendanceRecord.objects.filter(
            member=member, date__gte=first, date__lte=last, status=AttendanceRecord.STATUS_PRESENT,
        ).values_list('date', flat=True)
    )
    spans = [
        (m.start_date, m.end_date)
        for m in member.memberships.all()
        if m.start_date and m.end_date
    ]

    def covered(d):
        return any(s <= d <= e for s, e in spans)

    weeks, week = [], []
    lead = (first.weekday() + 1) % 7  # Sunday-first grid
    week.extend([None] * lead)
    present_count = absent_count = 0
    d = first
    while d <= last:
        if d in present:
            status = 'present'
            present_count += 1
        elif d <= today and covered(d):
            status = 'absent'
            absent_count += 1
        else:
            status = 'none'
        week.append({'day': d.day, 'date': d, 'status': status, 'is_today': d == today})
        if len(week) == 7:
            weeks.append(week)
            week = []
        d += timedelta(days=1)
    if week:
        week.extend([None] * (7 - len(week)))
        weeks.append(week)

    prev_month = (first - timedelta(days=1)).replace(day=1)
    next_month = last + timedelta(days=1)
    return {
        'year': year,
        'month': month,
        'label': first.strftime('%B %Y'),
        'weeks': weeks,
        'present_count': present_count,
        'absent_count': absent_count,
        'prev': {'month': prev_month.month, 'year': prev_month.year},
        'next': {'month': next_month.month, 'year': next_month.year},
    }


# ── Documents storage ──────────────────────────────────────────────────────────

def _cloudinary_ok() -> bool:
    from members.utils.member_photos import cloudinary_configured
    return cloudinary_configured()


def document_display_url(doc):
    if not doc:
        return None
    if doc.cloudinary_id and _cloudinary_ok():
        try:
            from members.utils.member_photos import _configure_cloudinary
            from cloudinary.utils import cloudinary_url
            _configure_cloudinary()
            url, _ = cloudinary_url(
                doc.cloudinary_id,
                type='authenticated',
                resource_type=doc.cloudinary_resource_type or 'image',
                sign_url=True,
                secure=True,
            )
            return url
        except Exception:
            logger.exception('Cloudinary URL failed for member document %s', doc.pk)
            return None
    if doc.file:
        try:
            return doc.file.url
        except Exception:
            return None
    return None


def _store_document(member, doc_type: str, uploaded, user):
    from django.conf import settings
    from members.models import MemberDocument

    doc, _ = MemberDocument.objects.get_or_create(member=member, doc_type=doc_type)
    old_cloud_id = doc.cloudinary_id
    old_resource = doc.cloudinary_resource_type or 'image'

    if _cloudinary_ok():
        from members.utils.member_photos import _configure_cloudinary
        import cloudinary.uploader
        _configure_cloudinary()
        folder = getattr(settings, 'CLOUDINARY_FOLDER', '').strip('/') or 'sky-high-gym'
        public_id = f'{folder}/members/documents/{member.reg_no or "m"}_{member.pk}_{doc_type}'
        uploaded.seek(0)
        result = cloudinary.uploader.upload(
            uploaded, public_id=public_id, overwrite=True, resource_type='auto',
            type='authenticated', invalidate=True,
        )
        doc.cloudinary_id = result.get('public_id') or public_id
        doc.cloudinary_resource_type = result.get('resource_type') or 'image'
        if doc.file:
            doc.file.delete(save=False)
            doc.file = None
        if old_cloud_id and (old_cloud_id != doc.cloudinary_id or old_resource != doc.cloudinary_resource_type):
            try:
                cloudinary.uploader.destroy(old_cloud_id, type='authenticated', resource_type=old_resource, invalidate=True)
            except Exception:
                logger.exception('Cloudinary delete failed for %s', old_cloud_id)
    else:
        if doc.file:
            doc.file.delete(save=False)
        ext = os.path.splitext(uploaded.name)[1].lower()
        doc.file.save(f'{member.pk}_{doc_type}{ext}', uploaded, save=False)
        doc.cloudinary_id = ''
        doc.cloudinary_resource_type = ''

    doc.filename = os.path.basename(uploaded.name)[:255]
    doc.uploaded_by = user
    doc.save()
    return doc


# ── Forms ──────────────────────────────────────────────────────────────────────

class MemberFollowUpForm(forms.Form):
    kind = forms.ChoiceField(choices=())
    scheduled_on = forms.DateTimeField(input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M'])
    membership = forms.IntegerField(required=False)
    assigned_trainer = forms.IntegerField(required=False)
    remarks = forms.CharField(required=False, max_length=2000)

    def __init__(self, *args, member=None, **kwargs):
        from members.models import MemberFollowUp
        super().__init__(*args, **kwargs)
        self.member = member
        self.fields['kind'].choices = MemberFollowUp.KIND_CHOICES

    def clean_membership(self):
        pk = self.cleaned_data.get('membership')
        if not pk:
            return None
        m = self.member.memberships.filter(pk=pk).first()
        if m is None:
            raise forms.ValidationError('Pick one of this member’s memberships.')
        return m

    def clean_assigned_trainer(self):
        from members.models import Employee
        pk = self.cleaned_data.get('assigned_trainer')
        if not pk:
            return None
        return Employee.objects.filter(pk=pk).first()


# ── POST endpoints ─────────────────────────────────────────────────────────────

def _require(user, action):
    if not (has_model_permission(user, 'Member', action) or user.is_superuser):
        raise PermissionDenied('You do not have permission to change this member.')


@login_required
@require_POST
def member_note_add(request, pk):
    from members.models import Member, MemberNote
    _require(request.user, 'change')
    member = get_object_or_404(Member.objects, pk=pk)
    remark = (request.POST.get('remark') or '').strip()
    if not remark:
        messages.error(request, 'Write a remark before saving the note.')
    else:
        MemberNote.objects.create(member=member, remark=remark[:5000], created_by=request.user)
        messages.success(request, 'Note added.')
    return redirect(section_url(member.pk, 'notes'))


@login_required
@require_POST
def member_followup_add(request, pk):
    from members.models import Member, MemberFollowUp
    _require(request.user, 'change')
    member = get_object_or_404(Member.objects, pk=pk)
    form = MemberFollowUpForm(request.POST, member=member)
    if form.is_valid():
        data = form.cleaned_data
        scheduled = data['scheduled_on']
        if timezone.is_naive(scheduled):
            scheduled = timezone.make_aware(scheduled)
        membership = data['membership']
        trainer = data['assigned_trainer'] or (membership.assigned_trainer if membership else None)
        MemberFollowUp.objects.create(
            member=member, kind=data['kind'], scheduled_on=scheduled, membership=membership,
            assigned_trainer=trainer, remarks=data['remarks'], created_by=request.user,
        )
        messages.success(request, 'Follow-up scheduled.')
    else:
        messages.error(request, 'Could not schedule that follow-up — check the date and type.')
    return redirect(section_url(member.pk, 'follow-ups'))


@login_required
@require_POST
def member_followup_done(request, pk, fu_pk):
    from members.models import MemberFollowUp
    _require(request.user, 'change')
    fu = get_object_or_404(MemberFollowUp, pk=fu_pk, member_id=pk)
    fu.status = MemberFollowUp.STATUS_DONE
    fu.completed_at = timezone.now()
    fu.save(update_fields=['status', 'completed_at'])
    messages.success(request, 'Follow-up marked done.')
    return redirect(section_url(pk, 'follow-ups'))


@login_required
@require_POST
def member_document_upload(request, pk):
    from members.models import Member, MemberDocument
    _require(request.user, 'change')
    member = get_object_or_404(Member.objects, pk=pk)
    doc_type = (request.POST.get('doc_type') or '').strip()
    uploaded = request.FILES.get('file')
    valid_types = dict(MemberDocument.TYPE_CHOICES)
    if doc_type not in valid_types or not uploaded:
        messages.error(request, 'Choose a document file to upload.')
    elif os.path.splitext(uploaded.name)[1].lower() not in DOCUMENT_EXTENSIONS:
        messages.error(request, 'Only jpg, jpeg, png or pdf files are allowed.')
    elif uploaded.size > DOCUMENT_MAX_BYTES:
        messages.error(request, 'File is too large (max 2 MB).')
    else:
        try:
            _store_document(member, doc_type, uploaded, request.user)
            messages.success(request, f'{valid_types[doc_type]} uploaded.')
        except Exception:
            logger.exception('Member document upload failed for member %s', member.pk)
            messages.error(request, 'Upload failed. Please try again.')
    return redirect(section_url(member.pk, 'documents'))


@login_required
@require_POST
def member_document_delete(request, pk, doc_pk):
    from members.models import MemberDocument
    _require(request.user, 'change')
    doc = get_object_or_404(MemberDocument, pk=doc_pk, member_id=pk)
    if doc.cloudinary_id and _cloudinary_ok():
        try:
            from members.utils.member_photos import _configure_cloudinary
            import cloudinary.uploader
            _configure_cloudinary()
            cloudinary.uploader.destroy(
                doc.cloudinary_id, type='authenticated',
                resource_type=doc.cloudinary_resource_type or 'image', invalidate=True,
            )
        except Exception:
            logger.exception('Cloudinary delete failed for member document %s', doc.pk)
    if doc.file:
        doc.file.delete(save=False)
    doc.delete()
    messages.success(request, 'Document removed.')
    return redirect(section_url(pk, 'documents'))
