"""
Audit middleware:
  - assigns a request_id (UUID) to every HTTP request
  - pushes ip / user-agent / method / path into thread-local context
    so model signals can read them without needing the request object
  - logs LOGIN events on auth transitions (if enabled)
  - clears context at end of request
"""
import uuid

from django.utils.deprecation import MiddlewareMixin


class AuditContextMiddleware(MiddlewareMixin):
    def process_request(self, request):
        from . import services
        request_id = uuid.uuid4()
        request.audit_request_id = request_id
        services.set_request_context(
            request_id=request_id,
            ip=request.META.get('REMOTE_ADDR', ''),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
            method=request.method,
            path=request.path,
            user=(
                request.user
                if getattr(request, 'user', None) and request.user.is_authenticated
                else None
            ),
        )
        return None

    def process_response(self, request, response):
        from . import services
        services.clear_request_context()
        return response

    def process_exception(self, request, exception):
        from . import services
        services.clear_request_context()
        return None