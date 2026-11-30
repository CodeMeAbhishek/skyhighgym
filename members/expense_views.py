"""Gym operating expenses (GymOwl /expenses/list parity)."""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission
from members.forms import ExpenseForm
from members.models import Expense
from members.utils.client_messages import client_safe_error
from members.utils.report_queries import default_sales_range, parse_report_date

User = get_user_model()


def _can_view_expenses(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Expense', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_add_expenses(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Expense', 'add')
        or has_model_permission(user, 'Expense', 'change')
    )


def _can_change_expenses(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Expense', 'change')
    )


def _can_delete_expenses(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Expense', 'delete')
    )


@login_required
@require_http_methods(['GET'])
def expense_list(request):
    if not _can_view_expenses(request.user):
        raise PermissionDenied('You do not have permission to view expenses.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    category = (request.GET.get('category') or '').strip().upper()
    staff_id = (request.GET.get('staff') or '').strip()

    qs = Expense.objects.select_related('created_by').filter(
        expense_date__gte=date_from,
        expense_date__lte=date_to,
    )
    if category and category in dict(Expense.CATEGORY_CHOICES):
        qs = qs.filter(category=category)
    if staff_id.isdigit():
        qs = qs.filter(created_by_id=int(staff_id))

    total_amount = qs.aggregate(
        total=Coalesce(Sum('amount'), Decimal('0')),
    )['total']

    paginator = Paginator(qs.order_by('-expense_date', '-pk'), 40)
    page_obj = paginator.get_page(request.GET.get('page'))

    staff_choices = (
        User.objects.filter(recorded_expenses__isnull=False)
        .distinct()
        .order_by('username')
    )

    return render(
        request,
        'members/expenses_list.html',
        {
            'page_obj': page_obj,
            'date_from': date_from,
            'date_to': date_to,
            'category': category,
            'staff_id': staff_id,
            'category_choices': Expense.CATEGORY_CHOICES,
            'staff_choices': staff_choices,
            'total_amount': total_amount,
            'expense_count': qs.count(),
            'can_add': _can_add_expenses(request.user),
            'can_change': _can_change_expenses(request.user),
            'can_delete': _can_delete_expenses(request.user),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def expense_add(request):
    if not _can_add_expenses(request.user):
        raise PermissionDenied('You do not have permission to add expenses.')

    form = ExpenseForm(request.POST or None, initial={'expense_date': timezone.now().date()})
    if request.method == 'POST' and form.is_valid():
        try:
            expense = form.save(commit=False)
            expense.created_by = request.user
            expense.save()
            messages.success(request, f'Recorded expense of ₹{expense.amount}.')
            return redirect('members:expense_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='save this expense'))

    return render(
        request,
        'members/expenses_form.html',
        {'form': form, 'title': 'Add expense'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def expense_edit(request, pk):
    if not _can_change_expenses(request.user):
        raise PermissionDenied('You do not have permission to edit expenses.')

    expense = get_object_or_404(Expense, pk=pk)
    form = ExpenseForm(request.POST or None, instance=expense)
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
            messages.success(request, 'Expense updated.')
            return redirect('members:expense_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this expense'))

    return render(
        request,
        'members/expenses_form.html',
        {'form': form, 'title': 'Edit expense', 'expense': expense},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def expense_delete(request, pk):
    if not _can_delete_expenses(request.user):
        raise PermissionDenied('You do not have permission to delete expenses.')

    expense = get_object_or_404(Expense, pk=pk)
    if request.method == 'POST':
        amount = expense.amount
        try:
            expense.delete()
            messages.success(request, f'Deleted expense of ₹{amount}.')
            return redirect('members:expense_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='delete this expense'))

    return render(
        request,
        'members/expenses_confirm_delete.html',
        {'expense': expense},
    )