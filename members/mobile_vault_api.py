"""
Owner member vault — mobile app only (/api/mobile/vault/).

Owners (not developer accounts) open it from the APK with 5 taps on the app bar
title plus a separate PIN. Every endpoint raises a plain 404 for anyone else so
the vault is indistinguishable from a missing route. There is no web UI.
"""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal
from functools import wraps

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from members.mobile_auth import user_from_bearer
from members.models import (
    GymProfileSettings,
    Member,
    MemberVisibilityLog,
    MobileStaffToken,
    PaymentHistory,
)

VAULT_UNLOCK_MINUTES = 10
VAULT_MAX_ATTEMPTS = 5
VAULT_LOCKOUT_MINUTES = 15
_PIN_RE = re.compile(r'^\d{4,6}$')
RS1_AMOUNT = Decimal('1.00')


def can_open_vault(user) -> bool:
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    from gym_manager.brand import is_developer_account
    from members.utils.owner_export import is_gym_owner_exporter

    if is_developer_account(user):
        return False
    return is_gym_owner_exporter(user)


def _vault_owner(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user, token = user_from_bearer(request)
        if user is None or not can_open_vault(user):
            raise Http404()
        request.user = user
        request.mobile_token = token
        return view_func(request, *args, **kwargs)

    return _wrapped


def _requires_unlock(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        token = request.mobile_token
        now = timezone.now()
        if not token.vault_unlocked_until or token.vault_unlocked_until <= now:
            return JsonResponse({'ok': False, 'error': 'Vault is locked.', 'locked': True}, status=403)
        token.vault_unlocked_until = now + timedelta(minutes=VAULT_UNLOCK_MINUTES)
        MobileStaffToken.objects.filter(pk=token.pk).update(vault_unlocked_until=token.vault_unlocked_until)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _body(request) -> dict:
    from members.mobile_api import _json_body

    return _json_body(request)


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or '').strip().lower() in {'1', 'true', 'yes', 'on'}


def _page_args(request):
    try:
        page = max(int(request.GET.get('page') or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        size = min(max(int(request.GET.get('page_size') or 50), 1), 200)
    except (TypeError, ValueError):
        size = 50
    return page, size


def _iso(dt):
    return dt.isoformat() if dt else None


def _series_label(reg_no: str) -> str:
    rn = (reg_no or '').strip().upper()
    if rn.startswith('UQ'):
        return 'UQ'
    if rn.isdigit():
        return 'Numeric'
    m = re.match(r'^([A-Z]+)\d+$', rn)
    return m.group(1) if m else 'Other'


def _rs1_count_subquery():
    return Coalesce(
        Subquery(
            PaymentHistory.all_objects.filter(member=OuterRef('pk'), amount=RS1_AMOUNT)
            .order_by()
            .values('member')
            .annotate(c=Count('pk'))
            .values('c')[:1],
            output_field=IntegerField(),
        ),
        Value(0),
    )


def _candidate_queryset(*, rs1: bool, uq: bool, q: str):
    """Visible members matching (Rs 1 invoice) OR (UQ series); no filter = everyone."""
    from members.filters import filter_member_search

    qs = Member.objects.all()
    cond = Q()
    if rs1:
        cond |= Q(pk__in=PaymentHistory.all_objects.filter(amount=RS1_AMOUNT).values('member_id'))
    if uq:
        cond |= Q(reg_no__istartswith='UQ')
    if rs1 or uq:
        qs = qs.filter(cond)
    if len(q) >= 2:
        qs = filter_member_search(qs, 'search', q)
    return qs


def _hidden_queryset(q: str):
    from members.filters import filter_member_search

    qs = Member.all_objects.filter(is_hidden=True)
    if len(q) >= 2:
        qs = filter_member_search(qs, 'search', q)
    return qs


def _serialize(member: Member) -> dict:
    return {
        'id': member.pk,
        'name': member.name or '',
        'reg_no': member.reg_no or '',
        'phone': member.phone or '',
        'series': _series_label(member.reg_no),
        'rs1_invoices': int(getattr(member, 'rs1_count', 0) or 0),
        'hidden_at': _iso(member.hidden_at),
    }


def _paged(request, qs):
    page, size = _page_args(request)
    qs = qs.annotate(rs1_count=_rs1_count_subquery()).order_by('name', 'pk')
    total = qs.count()
    offset = (page - 1) * size
    rows = [_serialize(m) for m in qs[offset: offset + size]]
    return {
        'ok': True,
        'results': rows,
        'page': page,
        'page_size': size,
        'total': total,
        'has_more': offset + len(rows) < total,
    }


def _filter_label(*, rs1: bool, uq: bool, select_all: bool) -> str:
    if not select_all:
        return 'picked'
    parts = [p for p, on in (('rs1', rs1), ('uq', uq)) if on]
    return 'all:' + ('+'.join(parts) if parts else 'everyone')


def _target_ids(body: dict, base_qs) -> tuple[list[int], str]:
    select_all = _truthy(body.get('select_all'))
    rs1 = _truthy(body.get('rs1'))
    uq = _truthy(body.get('uq'))
    if select_all:
        ids = list(base_qs(rs1=rs1, uq=uq, q=(body.get('q') or '').strip()).values_list('pk', flat=True))
    else:
        raw = body.get('ids') or []
        if not isinstance(raw, list):
            raw = []
        ids = []
        for v in raw:
            try:
                ids.append(int(v))
            except (TypeError, ValueError):
                continue
    return ids, _filter_label(rs1=rs1, uq=uq, select_all=select_all)


def _status_payload(request) -> dict:
    gym = GymProfileSettings.load()
    now = timezone.now()
    token = request.mobile_token
    locked_until = gym.vault_locked_until if gym.vault_locked_until and gym.vault_locked_until > now else None
    unlocked = bool(token.vault_unlocked_until and token.vault_unlocked_until > now)
    return {
        'ok': True,
        'pin_set': bool(gym.vault_pin_hash),
        'locked_until': _iso(locked_until),
        'unlocked': unlocked,
        'unlocked_until': _iso(token.vault_unlocked_until) if unlocked else None,
        'hidden_count': Member.all_objects.filter(is_hidden=True).count(),
    }


def _unlock_token(token, now):
    token.vault_unlocked_until = now + timedelta(minutes=VAULT_UNLOCK_MINUTES)
    MobileStaffToken.objects.filter(pk=token.pk).update(vault_unlocked_until=token.vault_unlocked_until)


def _check_pin_with_lockout(pin: str):
    """Return (ok, error_response). Wrong PINs count towards the shared lockout."""
    now = timezone.now()
    with transaction.atomic():
        gym = GymProfileSettings.objects.select_for_update().get(pk=GymProfileSettings.load().pk)
        if gym.vault_locked_until and gym.vault_locked_until > now:
            return False, JsonResponse(
                {'ok': False, 'error': 'Too many wrong PINs. Try again later.', 'locked_until': _iso(gym.vault_locked_until)},
                status=429,
            )
        if gym.vault_pin_hash and check_password(pin or '', gym.vault_pin_hash):
            gym.vault_failed_attempts = 0
            gym.vault_locked_until = None
            gym.save(update_fields=['vault_failed_attempts', 'vault_locked_until', 'updated_at'])
            return True, None
        attempts = int(gym.vault_failed_attempts or 0) + 1
        payload = {'ok': False, 'error': 'Wrong PIN.'}
        status = 403
        if attempts >= VAULT_MAX_ATTEMPTS:
            gym.vault_failed_attempts = 0
            gym.vault_locked_until = now + timedelta(minutes=VAULT_LOCKOUT_MINUTES)
            payload = {'ok': False, 'error': 'Too many wrong PINs. Try again later.', 'locked_until': _iso(gym.vault_locked_until)}
            status = 429
        else:
            gym.vault_failed_attempts = attempts
            payload['attempts_left'] = VAULT_MAX_ATTEMPTS - attempts
        gym.save(update_fields=['vault_failed_attempts', 'vault_locked_until', 'updated_at'])
        return False, JsonResponse(payload, status=status)


@csrf_exempt
@require_GET
@_vault_owner
def vault_status(request):
    return JsonResponse(_status_payload(request))


@csrf_exempt
@require_POST
@_vault_owner
def vault_set_pin(request):
    body = _body(request)
    new_pin = str(body.get('pin') or '').strip()
    if not _PIN_RE.match(new_pin):
        return JsonResponse({'ok': False, 'error': 'PIN must be 4 to 6 digits.'}, status=400)
    gym = GymProfileSettings.load()
    if gym.vault_pin_hash:
        ok, err = _check_pin_with_lockout(str(body.get('current_pin') or '').strip())
        if not ok:
            return err
    GymProfileSettings.objects.filter(pk=gym.pk).update(
        vault_pin_hash=make_password(new_pin),
        vault_failed_attempts=0,
        vault_locked_until=None,
        updated_at=timezone.now(),
    )
    _unlock_token(request.mobile_token, timezone.now())
    return JsonResponse(_status_payload(request))


@csrf_exempt
@require_POST
@_vault_owner
def vault_unlock(request):
    gym = GymProfileSettings.load()
    if not gym.vault_pin_hash:
        return JsonResponse({'ok': False, 'error': 'Set a vault PIN first.', 'pin_set': False}, status=409)
    ok, err = _check_pin_with_lockout(str(_body(request).get('pin') or '').strip())
    if not ok:
        return err
    _unlock_token(request.mobile_token, timezone.now())
    return JsonResponse(_status_payload(request))


@csrf_exempt
@require_POST
@_vault_owner
def vault_lock(request):
    token = request.mobile_token
    token.vault_unlocked_until = None
    MobileStaffToken.objects.filter(pk=token.pk).update(vault_unlocked_until=None)
    return JsonResponse({'ok': True, 'unlocked': False})


@csrf_exempt
@require_GET
@_vault_owner
@_requires_unlock
def vault_candidates(request):
    qs = _candidate_queryset(
        rs1=_truthy(request.GET.get('rs1')),
        uq=_truthy(request.GET.get('uq')),
        q=(request.GET.get('q') or '').strip(),
    )
    return JsonResponse(_paged(request, qs))


@csrf_exempt
@require_GET
@_vault_owner
@_requires_unlock
def vault_hidden(request):
    return JsonResponse(_paged(request, _hidden_queryset((request.GET.get('q') or '').strip())))


@csrf_exempt
@require_POST
@_vault_owner
@_requires_unlock
def vault_hide(request):
    ids, label = _target_ids(_body(request), _candidate_queryset)
    if not ids:
        return JsonResponse({'ok': False, 'error': 'No members selected.'}, status=400)
    now = timezone.now()
    with transaction.atomic():
        target = list(Member.all_objects.select_for_update().filter(pk__in=ids, is_hidden=False).values_list('pk', flat=True))
        Member.all_objects.filter(pk__in=target).update(is_hidden=True, hidden_at=now, hidden_by=request.user)
        MemberVisibilityLog.objects.bulk_create([
            MemberVisibilityLog(
                member_id=pk,
                action=MemberVisibilityLog.ACTION_HIDE,
                filter_used=label,
                changed_by=request.user,
            )
            for pk in target
        ])
    return JsonResponse({'ok': True, 'hidden': len(target)})


@csrf_exempt
@require_POST
@_vault_owner
@_requires_unlock
def vault_unhide(request):
    def _hidden_base(*, rs1, uq, q):
        return _hidden_queryset(q)

    ids, label = _target_ids(_body(request), _hidden_base)
    if not ids:
        return JsonResponse({'ok': False, 'error': 'No members selected.'}, status=400)
    with transaction.atomic():
        target = list(Member.all_objects.select_for_update().filter(pk__in=ids, is_hidden=True).values_list('pk', flat=True))
        Member.all_objects.filter(pk__in=target).update(is_hidden=False, hidden_at=None, hidden_by=None)
        MemberVisibilityLog.objects.bulk_create([
            MemberVisibilityLog(
                member_id=pk,
                action=MemberVisibilityLog.ACTION_UNHIDE,
                filter_used=label,
                changed_by=request.user,
            )
            for pk in target
        ])
    return JsonResponse({'ok': True, 'unhidden': len(target)})
