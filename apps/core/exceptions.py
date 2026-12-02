"""
Custom exception handler — returns a stable JSON envelope.

    {"detail": "...", "errors": {...}, "code": "..."}
"""
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return response

    detail = response.data if isinstance(response.data, dict) else {'detail': response.data}
    code = ''
    if isinstance(response.data, dict) and isinstance(response.data.get('detail'), str):
        code = ''
    response.data = {
        'detail': detail.get('detail') or 'Request failed.',
        'errors': {k: v for k, v in detail.items() if k != 'detail'},
        'code': code,
    }
    return response