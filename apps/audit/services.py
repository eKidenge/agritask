"""
Audit write path. Everything funnels through `record()`.

Public API:
    record(action, *, model_label='', object_pk='', actor=None,
           before=None, after=None, extra=None, severity=INFO,
           request=None, occurred_at=None) -> AuditLog
    log_read(domain, *, actor, resource_id, request=None, detail=None)
    log_custom(event, *, actor, extra, request=None)
    log_login(user, *, request, success)
    verify_chain(since=None) -> dict
    register_default_audited_models()
    diff_fields(old, new, skip=None) -> (before_changes, after_changes, changed)
"""
import hashlib
import json
import logging
import threading

from django.apps import apps
from django.db import transaction
from django.utils import timezone

from .models import (
    AuditLog, AuditAction, AuditSeverity, AuditedModel, SensitiveRead,
)

logger = logging.getLogger(__name__)

# Thread-local for request context set by middleware
_ctx = threading.local()


# ============================================================
# REQUEST CONTEXT
# ============================================================

def set_request_context(request_id, ip='', user_agent='', method='', path='', user=None):
    _ctx.request_id = str(request_id) if request_id else None
    _ctx.ip = ip or None
    _ctx.user_agent = (user_agent or '')[:500]
    _ctx.method = method or ''
    _ctx.path = (path or '')[:500]
    _ctx.user = user


def clear_request_context():
    for attr in ('request_id', 'ip', 'user_agent', 'method', 'path', 'user'):
        if hasattr(_ctx, attr):
            delattr(_ctx, attr)


def _ctx_get(name, default=None):
    return getattr(_ctx, name, default)


# ============================================================
# CANONICALIZATION + CHECKSUM CHAIN
# ============================================================

def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)


def _compute_checksum(prev_checksum, row_dict):
    payload = prev_checksum + '|' + _canonical(row_dict)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _last_checksum():
    last = AuditLog.objects.order_by('-created_at').only('checksum').first()
    return last.checksum if last else ''


# ============================================================
# DIFF
# ============================================================

def diff_fields(old: dict, new: dict, skip=None):
    """
    Return (before_changes, after_changes, changed_fields).
    - before_changes = {field: old_value} for fields that changed
    - after_changes  = {field: new_value} for fields that changed
    - changed_fields = sorted list of field names
    """
    skip = set(skip or [])
    old = {k: v for k, v in (old or {}).items() if k not in skip}
    new = {k: v for k, v in (new or {}).items() if k not in skip}
    keys = set(old) | set(new)
    changed, before_changes, after_changes = [], {}, {}
    for k in keys:
        a, b = old.get(k), new.get(k)
        if a != b:
            changed.append(k)
            before_changes[k] = a
            after_changes[k] = b
    return before_changes, after_changes, sorted(changed)


# ============================================================
# CORE WRITE
# ============================================================

@transaction.atomic
def record(
    action,
    *,
    model_label='',
    object_pk='',
    actor=None,
    before=None,
    after=None,
    extra=None,
    severity=AuditSeverity.INFO,
    request=None,
    occurred_at=None,
):
    """
    Write one audit row. Safe to call inside any transaction.
    Never raises to the caller (logs exceptions internally).
    """
    try:
        # Request context (either explicit `request` or thread-local)
        req_id = _ctx_get('request_id')
        ip = _ctx_get('ip')
        ua = _ctx_get('user_agent', '')
        method = _ctx_get('method', '')
        path = _ctx_get('path', '')
        if request is not None:
            req_id = getattr(request, 'audit_request_id', None) or req_id
            ip = request.META.get('REMOTE_ADDR') or ip
            ua = request.META.get('HTTP_USER_AGENT', '') or ua
            method = request.method or method
            path = request.path or path
            if actor is None and getattr(request, 'user', None) and request.user.is_authenticated:
                actor = request.user

        actor_repr = ''
        if actor is not None:
            actor_repr = (
                getattr(actor, 'full_name', '')
                or getattr(actor, 'phone', '')
                or str(getattr(actor, 'pk', ''))
            )[:200]

        changed = sorted((set((before or {})) | set((after or {}))))
        row_dict = {
            'action': action,
            'model_label': model_label,
            'object_pk': str(object_pk or ''),
            'actor_id': str(actor.pk) if actor is not None else '',
            'before': before or {},
            'after': after or {},
            'changed_fields': changed,
            'extra': extra or {},
            'occurred_at': (occurred_at or timezone.now()).isoformat(),
        }

        prev = _last_checksum()
        checksum = _compute_checksum(prev, row_dict)

        log = AuditLog.objects.create(
            action=action,
            severity=severity,
            model_label=model_label,
            object_pk=str(object_pk or ''),
            actor=actor,
            actor_repr=actor_repr,
            before=before or {},
            after=after or {},
            changed_fields=changed,
            extra=extra or {},
            request_id=req_id,
            ip=ip or None,
            user_agent=ua,
            method=method,
            path=path,
            checksum=checksum,
            prev_checksum=prev,
            occurred_at=occurred_at or timezone.now(),
        )
        return log
    except Exception:
        logger.exception('audit.record failed for action=%s model=%s',
                         action, model_label)
        return None


# ============================================================
# CONVENIENCE WRITERS
# ============================================================

def log_read(domain, *, actor, resource_id='', request=None, detail=None,
             ip=None):
    """
    Log a sensitive read. Writes both a SensitiveRead (fast query)
    AND an AuditLog row (chain integrity).
    """
    log = record(
        AuditAction.READ,
        model_label=f'sensitive.{domain}',
        object_pk=str(resource_id or ''),
        actor=actor,
        extra={'domain': domain, **(detail or {})},
        request=request,
        severity=AuditSeverity.INFO,
    )
    try:
        SensitiveRead.objects.create(
            domain=domain,
            actor=actor,
            resource_id=str(resource_id or ''),
            request_id=getattr(log, 'request_id', None),
            ip=ip or (getattr(log, 'ip', None) if log else None),
            detail=detail or {},
            audit_log=log,
        )
    except Exception:
        logger.exception('sensitive_read write failed for domain=%s', domain)
    return log


def log_custom(event, *, actor=None, extra=None, request=None,
               severity=AuditSeverity.INFO):
    return record(
        AuditAction.CUSTOM,
        model_label=f'event.{event}',
        actor=actor,
        extra=extra or {},
        request=request,
        severity=severity,
    )


def log_login(user, *, request=None, success=True, reason=''):
    action = AuditAction.LOGIN if success else AuditAction.LOGIN_FAILED
    sev = AuditSeverity.INFO if success else AuditSeverity.WARN
    return record(
        action, actor=user, request=request,
        extra={'reason': reason} if reason else {},
        severity=sev,
    )


def log_logout(user, *, request=None):
    return record(AuditAction.LOGOUT, actor=user, request=request)


def log_export(user, *, dataset_slug, version, fmt, rows, request=None):
    return record(
        AuditAction.EXPORT,
        model_label='datasets.ExportJob',
        object_pk=str(version),
        actor=user,
        extra={
            'dataset_slug': dataset_slug, 'version': version,
            'format': fmt, 'rows': rows,
        },
        request=request,
        severity=AuditSeverity.INFO,
    )


def log_consent_change(user, *, purpose, new_status, request=None):
    return record(
        AuditAction.CONSENT,
        model_label='datasets.ConsentRecord',
        object_pk=purpose,
        actor=user,
        extra={'purpose': purpose, 'new_status': new_status},
        request=request,
        severity=AuditSeverity.INFO,
    )


# ============================================================
# SIGNAL HOOKS (called by signals.py)
# ============================================================

def _model_snapshot(instance, skip=None):
    """Return dict of field values, skipping sensitive fields."""
    skip = set(skip or [])
    data = {}
    for f in instance._meta.concrete_fields:
        if f.name in skip:
            continue
        try:
            val = getattr(instance, f.name, None)
            if hasattr(val, 'isoformat'):
                val = val.isoformat()
            elif hasattr(val, 'pk'):
                val = str(val.pk)
            elif isinstance(val, (list, dict)):
                val = json.loads(json.dumps(val, default=str))
            data[f.name] = val
        except Exception:
            data[f.name] = None
    return data


def _is_audited(model_label):
    row = (
        AuditedModel.objects
        .filter(model_label=model_label, enabled=True)
        .only('skip_fields')
        .first()
    )
    return row.skip_fields if row else None


def on_model_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    label = f'{sender._meta.app_label}.{sender.__name__}'
    skip = _is_audited(label)
    if skip is None:
        return

    after = _model_snapshot(instance, skip=skip)
    action = AuditAction.CREATE if created else AuditAction.UPDATE
    actor = _ctx_get('user')

    if created:
        record(
            action, model_label=label, object_pk=instance.pk,
            actor=actor, after=after,
        )
    else:
        # We only have `after`; to compute a diff we need the old row.
        # Using `instance._state` won't help — so we snapshot before
        # saving in signals.py and pass it in via `pre_save` cache.
        cached = getattr(instance, '_audit_before', None)
        if cached is not None:
            before_changes, after_changes, changed = diff_fields(
                cached, after, skip=skip,
            )
            if changed:
                record(
                    action, model_label=label, object_pk=instance.pk,
                    actor=actor, before=before_changes, after=after_changes,
                )


def on_model_deleted(sender, instance, **kwargs):
    label = f'{sender._meta.app_label}.{sender.__name__}'
    skip = _is_audited(label)
    if skip is None:
        return
    before = _model_snapshot(instance, skip=skip)
    record(
        AuditAction.DELETE, model_label=label, object_pk=instance.pk,
        actor=_ctx_get('user'), before=before,
        severity=AuditSeverity.WARN,
    )


# ============================================================
# CHAIN VERIFY
# ============================================================

def verify_chain(since=None):
    """
    Walk every audit row (or those since `since`) and confirm each
    checksum is valid and chains to the previous row's checksum.
    Returns dict with `ok`, `checked`, `first_broken`.
    """
    qs = AuditLog.objects.order_by('created_at', 'id')
    if since is not None:
        qs = qs.filter(created_at__gte=since)

    prev = ''
    n = 0
    for log in qs.iterator(chunk_size=500):
        if log.prev_checksum != prev:
            return {
                'ok': False, 'checked': n,
                'first_broken': str(log.id),
                'reason': f'prev_checksum mismatch: expected {prev!r} got {log.prev_checksum!r}',
            }
        row_dict = {
            'action': log.action,
            'model_label': log.model_label,
            'object_pk': log.object_pk,
            'actor_id': str(log.actor_id) if log.actor_id else '',
            'before': log.before,
            'after': log.after,
            'changed_fields': log.changed_fields,
            'extra': log.extra,
            'occurred_at': log.occurred_at.isoformat(),
        }
        expected = _compute_checksum(prev, row_dict)
        if expected != log.checksum:
            return {
                'ok': False, 'checked': n,
                'first_broken': str(log.id),
                'reason': 'checksum mismatch (row was mutated)',
            }
        prev = log.checksum
        n += 1
    return {'ok': True, 'checked': n, 'first_broken': None, 'reason': ''}


# ============================================================
# REGISTRY SEED
# ============================================================

def register_default_audited_models():
    """
    Seed the audited registry with the platform's writable models.
    Called from `apps.ready()`. Safe to run repeatedly.
    """
    defaults = [
        ('accounts.User',
         ['password', 'last_login']),
        ('workers.WorkerProfile', []),
        ('tasks.Task', []),
        ('tasks.TaskCategory', []),
        ('submissions.Submission', []),
        ('advisory.Advisory', []),
        ('payments.Payment', ['raw_request', 'raw_response']),
        ('payments.Payout', []),
        ('payments.Wallet', []),
        ('notifications.Notification', ['body', 'body_html']),
        ('datasets.ConsentRecord', []),
        ('datasets.Dataset', []),
        ('datasets.DatasetVersion', []),
        ('datasets.ExportJob', []),
    ]
    for label, skip in defaults:
        AuditedModel.objects.get_or_create(
            model_label=label,
            defaults={'skip_fields': skip, 'enabled': True},
        )