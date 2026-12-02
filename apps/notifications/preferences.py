"""
Preference helpers: defaults, quiet-hours evaluation, address resolution.
"""
from django.utils import timezone

from .models import (
    NotificationPreference, QuietHours, DeviceToken, Channel, Priority,
)


DEFAULT_CHANNELS_BY_EVENT = {
    'TASK_ASSIGNED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'TASK_STARTED': [Channel.PUSH, Channel.IN_APP],
    'TASK_SUBMITTED': [Channel.IN_APP],
    'TASK_APPROVED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'TASK_REJECTED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'SUBMISSION_REVIEWED': [Channel.PUSH, Channel.IN_APP],
    'ADVISORY_GENERATED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'ADVISORY_ACTIONED': [Channel.IN_APP],
    'PAYMENT_ESCROW_FUNDED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'PAYMENT_SUCCEEDED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'PAYMENT_FAILED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'PAYOUT_PAID': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'PAYOUT_FAILED': [Channel.SMS, Channel.IN_APP],
    'WALLET_TOPUP': [Channel.SMS, Channel.IN_APP],
    'WALLET_WITHDRAWAL': [Channel.SMS, Channel.IN_APP],
    'WORKER_VERIFIED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'WORKER_REJECTED': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
    'ACCOUNT_WELCOME': [Channel.SMS, Channel.EMAIL, Channel.IN_APP],
    'WEATHER_ALERT': [Channel.SMS, Channel.PUSH, Channel.IN_APP],
}


def default_channels(event_type):
    return DEFAULT_CHANNELS_BY_EVENT.get(event_type, [Channel.IN_APP])


def is_enabled(user, event_type, channel):
    """Returns True if user opted in (or no explicit pref → use default)."""
    pref = NotificationPreference.objects.filter(
        user=user, event_type=event_type, channel=channel
    ).first()
    if pref is not None:
        return pref.enabled
    return channel in default_channels(event_type)


def address_for(user, channel):
    """Resolve where to send this channel."""
    if channel == Channel.EMAIL:
        return user.email or ''
    if channel == Channel.SMS:
        return user.phone or ''
    if channel == Channel.PUSH:
        tok = DeviceToken.objects.filter(user=user, is_active=True).order_by('-last_seen_at').first()
        return tok.token if tok else ''
    return ''  # IN_APP is stored, no external address


def apply_quiet_hours(user, priority):
    """
    Returns (allowed_now, scheduled_for).
    Critical bypasses quiet hours.
    """
    if priority == Priority.CRITICAL:
        return True, timezone.now()
    qh = QuietHours.objects.filter(user=user, enabled=True).first()
    if not qh or not qh.is_quiet_now():
        return True, timezone.now()
    if qh.allow_critical and priority == Priority.HIGH:
        return True, timezone.now()
    # schedule for end_time today or tomorrow
    now = timezone.localtime()
    end = now.replace(
        hour=qh.end_time.hour, minute=qh.end_time.minute, second=0, microsecond=0
    )
    if end <= now:
        end = end + timezone.timedelta(days=1)
    return False, end