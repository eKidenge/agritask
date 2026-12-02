"""Lightweight utilities middleware. Optional for each deployment."""
import time
import logging

logger = logging.getLogger(__name__)


class RequestTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.monotonic()
        response = self.get_response(request)
        duration = (time.monotonic() - start) * 1000
        response['X-Response-Time-ms'] = f'{duration:.2f}'
        return response