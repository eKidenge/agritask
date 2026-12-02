"""
SMS adapter. Africa's Talking is the standard for Kenya.
In dev (NOTIFICATIONS_SKIP_SMS=True) it logs and returns success so nothing breaks.
Set NOTIFICATIONS_SMS_PROVIDER to 'africastalking' and provide credentials in settings to go live.
"""
import hashlib
import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def send_sms(*, to_address, body):
    if not to_address:
        return False, '', 'no phone'
    if getattr(settings, 'NOTIFICATIONS_SKIP_SMS', True):
        ref = 'SMS_STUB_' + hashlib.md5(f"{to_address}:{body}".encode()).hexdigest()[:12]
        logger.info('[SMS stub] → %s: %s', to_address, body[:80])
        return True, ref, None

    provider = getattr(settings, 'NOTIFICATIONS_SMS_PROVIDER', 'africastalking')
    if provider != 'africastalking':
        return False, '', f'unsupported provider {provider}'

    try:
        import africastalking
        africastalking.initialize(
            getattr(settings, 'AT_USERNAME', ''),
            getattr(settings, 'AT_API_KEY', ''),
        )
        sms = africastalking.SMS
        res = sms.send(body, [to_address], sender_id=getattr(settings, 'AT_SENDER_ID', None))
        # res = {'SMSMessageData': {'Recipients': [{'messageId': '...', 'status': 'Success'}]}}
        recipients = (res.get('SMSMessageData') or {}).get('Recipients') or []
        if recipients and recipients[0].get('status') == 'Success':
            return True, recipients[0].get('messageId', ''), None
        return False, '', str(res)
    except Exception as e:
        logger.exception('sms send failed')
        return False, '', str(e)