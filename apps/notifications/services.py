"""
The fan-out engine.

Public API:
  dispatch(event_type, context, recipients, priority=..., dedup_suffix=..., extra_context=None)

`recipients` = list of User objects (or a single User).
`context`   = dict of template variables, plus optional 'context_type'/'context_id'.
"""
import logging
from string import Template

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User

from .models import (
    Notification, NotificationTemplate, Channel, Priority,
    NotificationStatus,
)
from .preferences import (
    is_enabled, address_for, apply_quiet_hours, default_channels,
)
from .email import send_email
from .sms import send_sms
from .push import send_push

logger = logging.getLogger(__name__)


def _pick_template(event_type, channel, language='en'):
    t = NotificationTemplate.objects.filter(
        event_type=event_type, channel=channel, language=language, is_active=True
    ).order_by('-version').first()
    if t:
        return t
    return NotificationTemplate.objects.filter(
        event_type=event_type, channel=channel, language='en', is_active=True
    ).order_by('-version').first()


def _render(text, context):
    if not text:
        return ''
    try:
        return Template(text).safe_substitute(**{k: (v if v is not None else '') for k, v in context.items()})
    except Exception:
        logger.exception('template render failed')
        return text


def _resolve_language(user):
    return getattr(user, 'preferred_language', 'en') or 'en'


@transaction.atomic
def _create_notification(*, user, event_type, channel, context, priority,
                         dedup_key, context_type='', context_id='',
                         scheduled_for=None, quiet_hours_applied=False):
    language = _resolve_language(user)
    tmpl = _pick_template(event_type, channel, language)

    rendered = {
        'title': _render(tmpl.title if tmpl else '', context),
        'subject': _render(tmpl.subject if tmpl else '', context),
        'body': _render(tmpl.body if tmpl else '', context),
        'body_html': _render(tmpl.body_html if tmpl else '', context),
        'payload': dict(tmpl.push_payload or {}) if tmpl else {},
    }
    if not rendered['body'] and channel == Channel.IN_APP:
        rendered['body'] = rendered['title'] or f"{event_type}"

    notif, created = Notification.objects.get_or_create(
        dedup_key=dedup_key,
        defaults={
            'user': user,
            'event_type': event_type,
            'channel': channel,
            'priority': priority,
            'status': NotificationStatus.QUEUED,
            'template': tmpl,
            'title': rendered['title'],
            'subject': rendered['subject'],
            'body': rendered['body'],
            'body_html': rendered['body_html'],
            'payload': rendered['payload'],
            'to_address': address_for(user, channel),
            'context_type': context_type,
            'context_id': str(context_id or ''),
            'scheduled_for': scheduled_for or timezone.now(),
            'quiet_hours_applied': quiet_hours_applied,
        },
    )
    return notif, created


def _send_now(notif):
    """Perform the actual send for a QUEUED notification."""
    notif.mark_sending()

    if notif.channel == Channel.IN_APP:
        # In-app = delivered on creation; no external call
        notif.mark_sent(provider_ref='IN_APP')
        notif.mark_delivered()
        return notif

    if notif.channel == Channel.EMAIL:
        ok, ref, err = send_email(
            to_address=notif.to_address,
            subject=notif.subject,
            body=notif.body,
            body_html=notif.body_html,
        )
    elif notif.channel == Channel.SMS:
        ok, ref, err = send_sms(to_address=notif.to_address, body=notif.body)
    elif notif.channel == Channel.PUSH:
        ok, ref, err = send_push(
            device_token=notif.to_address,
            title=notif.title or notif.subject or 'AgriTask',
            body=notif.body,
            payload=notif.payload,
        )
    else:
        ok, ref, err = False, '', f'unknown channel {notif.channel}'

    if ok:
        notif.mark_sent(provider_ref=ref or '')
    else:
        notif.mark_failed(err or 'send failed')
    return notif


def dispatch(event_type, context, recipients, priority=Priority.NORMAL,
             dedup_suffix='', context_type='', context_id='', immediate=True):
    """
    Main entry point. Returns list of Notification objects (created or existing).

    - `recipients`: User | [User] | QuerySet[User]
    - `context`: dict of vars for templates
    - `dedup_suffix`: appended to dedup_key; use a stable ID (task id, payment id)
    """
    if isinstance(recipients, User):
        recipients = [recipients]
    elif hasattr(recipients, '__iter__'):
        recipients = list(recipients)
    else:
        recipients = []

    # Resolve context_type/id if the caller passed it in context
    if not context_type:
        context_type = str(context.get('context_type') or '')
    if not context_id:
        context_id = str(context.get('context_id') or '')

    created_all = []
    for user in recipients:
        if not user or not getattr(user, 'is_active', True):
            continue

        # Determine channels: preference-backed, or event defaults
        channels = [c for c in default_channels(event_type) if is_enabled(user, event_type, c)]
        if not channels:
            # fall back to in-app so the user still sees it
            channels = [Channel.IN_APP]

        for channel in channels:
            allowed, scheduled = apply_quiet_hours(user, priority)
            dedup_key = f"{event_type}:{user.id}:{channel}:{dedup_suffix or context_id or ''}"

            notif, created = _create_notification(
                user=user, event_type=event_type, channel=channel,
                context=context, priority=priority,
                dedup_key=dedup_key,
                context_type=context_type, context_id=context_id,
                scheduled_for=scheduled,
                quiet_hours_applied=not allowed,
            )
            created_all.append((notif, created))

            if not created:
                continue
            if not allowed:
                continue  # queued until quiet hours end
            if immediate:
                try:
                    _send_now(notif)
                except Exception:
                    logger.exception('send failed for %s', notif.id)
                    notif.mark_failed('dispatch exception')

    return [n for n, _ in created_all]


def send_queued(limit=200):
    """
    Send any QUEUED notifications whose scheduled_for ≤ now.
    Called from cron / Celery beat.
    """
    now = timezone.now()
    qs = (Notification.objects
          .filter(status=NotificationStatus.QUEUED, scheduled_for__lte=now)
          .order_by('scheduled_for')[:limit])
    out = []
    for n in qs:
        try:
            _send_now(n)
        except Exception:
            logger.exception('send_queued failed for %s', n.id)
            n.mark_failed('send_queued exception')
        out.append(n)
    return out


def retry_failed(limit=100):
    """Manually re-queue FAILED notifications that have retries left."""
    qs = (Notification.objects
          .filter(status=NotificationStatus.FAILED, retry_count__lt=3)
          .order_by('created_at')[:limit])
    for n in qs:
        n.status = NotificationStatus.QUEUED
        n.scheduled_for = timezone.now()
        n.save(update_fields=['status', 'scheduled_for', 'updated_at'])
    return qs.count()