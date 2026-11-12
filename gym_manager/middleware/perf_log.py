"""
Phase 0 performance probe: log SQL count + wall time per request.

Enable with PERF_LOG=True. Works with DEBUG=False (uses execute_wrapper).
Turn off after measuring — logging has cost.
"""

from __future__ import annotations

import logging
import time

from django.conf import settings
from django.db import connection

logger = logging.getLogger('vfg.perf')


class _QueryCounter:
    def __init__(self):
        self.count = 0

    def __call__(self, execute, sql, params, many, context):
        self.count += 1
        return execute(sql, params, many, context)


class PerfLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, 'PERF_LOG', False):
            return self.get_response(request)

        path = request.path or ''
        if path.startswith('/static/') or path == '/healthz':
            return self.get_response(request)

        counter = _QueryCounter()
        started = time.perf_counter()
        with connection.execute_wrapper(counter):
            response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - started) * 1000

        logger.warning(
            'PERF %s %s → %s | %.0fms | %d SQL',
            request.method,
            path,
            getattr(response, 'status_code', '?'),
            elapsed_ms,
            counter.count,
        )
        response['X-VFG-Query-Count'] = str(counter.count)
        response['X-VFG-Time-Ms'] = f'{elapsed_ms:.0f}'
        return response
