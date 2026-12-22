"""
Owner notification inbox — mobile app only (/api/mobile/notifications/).

Gym owners and developer accounts read login, OTP, and SMS logs here.
Every endpoint raises a plain 404 for anyone else so the inbox is
indistinguishable from a missing route.
"""
from __future__ import annotations

from functools import wraps

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from members.mobile_auth import user_from_bearer
from members.models import OwnerEventLog, OwnerNotification
from members.utils.owner_notifications import serialize_notification, unread_badge_count


def can_view_notifications(user) -> bool:
    from members.mobile_vault_api import can_open_vault

    return can_open_vault(user)


def _notify_owner(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user, token = user_from_bearer(request)
        if user is None or not can_view_notifications(user):
            raise Http404()
        request.user = user
        request.mobile_token = token
        return view_func(request, *args, **kwargs)

    return _wrapped


def _base_qs(user):
    return (
        OwnerNotification.objects.filter(recipient=user)
        .select_related('event', 'event__actor', 'event__member')
        .exclude(event__member__is_hidden=True)
    )


@csrf_exempt
@require_GET
@_notify_owner
def notifications_list(request):
    qs = _base_qs(request.user)
    kind = (request.GET.get('kind') or '').strip().lower()
    status = (request.GET.get('status') or '').strip().lower()
    unread = (request.GET.get('unread') or '').strip().lower()
    q = (request.GET.get('q') or '').strip()

    if kind in {OwnerEventLog.KIND_LOGIN, OwnerEventLog.KIND_OTP, OwnerEventLog.KIND_SMS}:
        qs = qs.filter(event__kind=kind)
    if status:
        qs = qs.filter(event__status=status)
    if unread in {'1', 'true', 'yes'}:
        qs = qs.filter(read_at__isnull=True)
    if q:
        qs = qs.filter(
            Q(event__title__icontains=q)
            | Q(event__detail__icontains=q)
            | Q(event__event__icontains=q)
            | Q(event__actor__username__icontains=q)
            | Q(event__member__sms_logs__message__icontains=q)
        ).distinct()

    try:
        page = max(int(request.GET.get('page') or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = min(max(int(request.GET.get('page_size') or 25), 1), 50)
    except (TypeError, ValueError):
        page_size = 25

    paginator = Paginator(qs.order_by('-event__created_at', '-id'), page_size)
    page_obj = paginator.get_page(page)
    return JsonResponse({
        'ok': True,
        'results': [serialize_notification(row) for row in page_obj.object_list],
        'page': page_obj.number,
        'page_size': page_size,
        'total': paginator.count,
        'has_more': page_obj.has_next(),
        'unread_count': unread_badge_count(request.user),
    })


@csrf_exempt
@require_GET
@_notify_owner
def notifications_unread_count(request):
    return JsonResponse({
        'ok': True,
        'unread_count': unread_badge_count(request.user),
    })


@csrf_exempt
@require_POST
@_notify_owner
def notifications_mark_read(request, pk):
    row = OwnerNotification.objects.filter(pk=pk, recipient=request.user).first()
    if row is None:
        raise Http404()
    if row.read_at is None:
        row.read_at = timezone.now()
        row.save(update_fields=['read_at'])
    return JsonResponse({
        'ok': True,
        'unread_count': unread_badge_count(request.user),
    })


@csrf_exempt
@require_POST
@_notify_owner
def notifications_mark_unread(request, pk):
    row = OwnerNotification.objects.filter(pk=pk, recipient=request.user).first()
    if row is None:
        raise Http404()
    if row.read_at is not None:
        row.read_at = None
        row.save(update_fields=['read_at'])
    return JsonResponse({
        'ok': True,
        'unread_count': unread_badge_count(request.user),
    })


@csrf_exempt
@require_POST
@_notify_owner
def notifications_read_all(request):
    OwnerNotification.objects.filter(
        recipient=request.user, read_at__isnull=True
    ).update(read_at=timezone.now())
    return JsonResponse({
        'ok': True,
        'unread_count': 0,
    })
