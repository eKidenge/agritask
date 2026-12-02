"""
Push adapter (FCM). In dev, logs and returns success.
Set NOTIFICATIONS_SKIP_PUSH=False and provide FCM credentials to go live.
"""
import hashlib
import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def send_push(*, device_token, title, body, payload=None):
    if not device_token:
        return False, '', 'no device token'
    if getattr(settings, 'NOTIFICATIONS_SKIP_PUSH', True):
        ref = 'PUSH_STUB_' + hashlib.md5(
            f"{device_token}:{title}:{body}".encode()
        ).hexdigest()[:12]
        logger.info('[Push stub] → …%s: %s', device_token[-8:], title)
        return True, ref, None

    try:
        import firebase_admin
        from firebase_admin import messaging, credentials
        if not firebase_admin._apps:
            cred = credentials.Certificate(getattr(settings, 'FCM_SERVICE_ACCOUNT_PATH'))
            firebase_admin.initialize_app(cred)
        message = messaging.Message(
            token=device_token,
            notification=messaging.Notification(title=title, body=body),
            data={k: str(v) for k, v in (payload or {}).items()},
        )
        resp = messaging.send(message)
        return True, resp, None
    except Exception as e:
        logger.exception('push send failed')
        return False, '', str(e)