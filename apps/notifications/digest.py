"""
Digest builder: bundles unread IN_APP / PUSH items from the last day/week
into one EMAIL per user.
"""
from datetime import timedelta

from django.utils import timezone

from .models import (
    Notification, NotificationStatus, DigestPreference, DigestRun,
    Channel,
)
from .email import send_email


def build_digest_for_user(user, period_start, period_end, channel=Channel.EMAIL):
    notifs = (Notification.objects
              .filter(user=user, created_at__gte=period_start,
                      created_at__lte=period_end,
                      status__in=[NotificationStatus.SENT, NotificationStatus.DELIVERED])
              .exclude(channel=Channel.EMAIL)
              .order_by('-created_at'))

    run = DigestRun.objects.create(
        user=user,
        period_start=period_start,
        period_end=period_end,
        notification_count=notifs.count(),
        channel=channel,
    )
    if not notifs.exists():
        run.status = NotificationStatus.CANCELLED
        run.save(update_fields=['status'])
        return run

    lines = [f"AgriTask digest — {period_start:%Y-%m-%d} to {period_end:%Y-%m-%d}", ""]
    for n in notifs[:50]:
        lines.append(f"• [{n.get_event_type_display()}] {n.title or n.body[:60]}")
    body = "\n".join(lines)

    ok, ref, err = send_email(
        to_address=user.email,
        subject=f"AgriTask daily digest ({period_start:%d %b})",
        body=body,
    )
    if ok:
        run.status = NotificationStatus.SENT
        run.sent_at = timezone.now()
        run.save(update_fields=['status', 'sent_at'])
    else:
        run.status = NotificationStatus.FAILED
        run.failure_reason = err or 'send failed'
        run.save(update_fields=['status', 'failure_reason'])
    return run


def run_all_digests():
    from apps.accounts.models import User
    now = timezone.now()
    results = []
    for pref in DigestPreference.objects.filter(enabled=True).select_related('user'):
        delta = timedelta(days=1) if pref.frequency == 'daily' else timedelta(days=7)
        run = build_digest_for_user(pref.user, now - delta, now, channel=pref.channel)
        results.append(run)
    return results