"""Shared pagination helpers for operational report screens."""

from __future__ import annotations

from django.core.paginator import Paginator

REPORT_PAGE_SIZES = (10, 25, 50)
DEFAULT_REPORT_PAGE_SIZE = 25  # GymOWl uses a small page size; staff can switch via Rows.


def report_per_page(request) -> int:
    raw = request.GET.get('per_page') or request.GET.get('page_size')
    try:
        size = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_REPORT_PAGE_SIZE
    return size if size in REPORT_PAGE_SIZES else DEFAULT_REPORT_PAGE_SIZE


def report_filter_qs(request, *, drop: tuple[str, ...] = ('page',)) -> str:
    params = request.GET.copy()
    for key in drop:
        params.pop(key, None)
    return params.urlencode()


def paginate_report(request, object_list):
    """Return (page_obj, template context for report pagination UI)."""
    per_page = report_per_page(request)
    page_obj = Paginator(object_list, per_page).get_page(request.GET.get('page'))
    number = page_obj.number
    total = page_obj.paginator.num_pages
    window = 2
    start = max(1, number - window)
    end = min(total, number + window)
    return page_obj, {
        'page_obj': page_obj,
        'per_page': per_page,
        'page_sizes': REPORT_PAGE_SIZES,
        'filter_qs': report_filter_qs(request),
        'page_numbers': list(range(start, end + 1)),
    }
