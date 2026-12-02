"""
Wire Django signals to the audit services.

  - post_save / post_delete → on_model_saved / on_model_deleted
  - pre_save → capture the *current* DB row so the save handler has a
    before-snapshot to diff against

Only models in the `AuditedModel` registry (enabled=True) are logged.
"""
from django.db.models.signals import post_save, pre_save, post_delete
from django.dispatch import receiver

from .services import (
    _model_snapshot, _is_audited, on_model_saved, on_model_deleted,
)


@receiver(pre_save)
def _audit_pre_save(sender, instance, **kwargs):
    """
    Stash a snapshot of the DB row's current state on the instance so
    the post_save handler can compute a diff. No-ops for new rows.
    """
    label = f'{sender._meta.app_label}.{sender.__name__}'
    skip = _is_audited(label)
    if skip is None:
        return
    if instance.pk is None:
        return
    try:
        old = sender._default_manager.filter(pk=instance.pk).first()
        if old is not None:
            instance._audit_before = _model_snapshot(old, skip=skip)
    except Exception:
        # Never break a save because of audit
        pass


@receiver(post_save)
def _audit_post_save(sender, instance, created, raw=False, **kwargs):
    on_model_saved(sender, instance, created, raw=raw, **kwargs)


@receiver(post_delete)
def _audit_post_delete(sender, instance, **kwargs):
    on_model_deleted(sender, instance, **kwargs)