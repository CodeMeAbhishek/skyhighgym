from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render

from members.enhanced_permissions import has_model_permission
from members.models import Member, MemberPlan


def _can_access_plans(user):
    return (
        user.is_superuser
        or has_model_permission(user, 'MemberPlan', 'view')
        or has_model_permission(user, 'MemberPlan', 'generate')
        or has_model_permission(user, 'Member', 'view')
    )


@login_required
def workout_card_hub(request):
    """Members Workout Card nav → AI workout hub (search member + recent workouts)."""
    if not _can_access_plans(request.user):
        raise PermissionDenied

    q = (request.GET.get('q') or '').strip()
    members = []
    searched = bool(q)
    if searched:
        members = list(
            Member.objects.filter(
                Q(name__icontains=q)
                | Q(reg_no__icontains=q)
                | Q(phone__icontains=q)
            ).order_by('name')[:12]
        )

    recent_plans = (
        MemberPlan.objects.filter(
            kind__in=[MemberPlan.KIND_WORKOUT, MemberPlan.KIND_COMBINED],
        )
        .exclude(member__is_hidden=True)
        .select_related('member', 'created_by')
        .order_by('-created_at')[:15]
    )
    can_generate = (
        request.user.is_superuser
        or has_model_permission(request.user, 'MemberPlan', 'generate')
    )

    return render(request, 'members/workout_card_hub.html', {
        'q': q,
        'searched': searched,
        'members': members,
        'recent_plans': recent_plans,
        'can_generate': can_generate,
    })
