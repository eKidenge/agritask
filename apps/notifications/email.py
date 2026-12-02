"""
Email adapter. Uses Django's EMAIL_BACKEND (console in dev).
Returns (success, provider_ref, error).
"""
import logging
from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)


def send_email(*, to_address, subject, body, body_html='', from_email=None):
    if not to_address:
        return False, '', 'no email address'
    from_email = from_email or getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@agritask.local')
    try:
        msg = EmailMultiAlternatives(
            subject=subject or 'AgriTask',
            body=body or '',
            from_email=from_email,
            to=[to_address],
        )
        if body_html:
            msg.attach_alternative(body_html, 'text/html')
        msg.send(fail_silently=False)
        return True, 'console', None
    except Exception as e:
        logger.exception('email send failed')
        return False, '', str(e)