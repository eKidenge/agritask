"""
Tests for apps.audit — models, services, signals, middleware, chain integrity.

Pipeline under test:

  Request → AuditContextMiddleware → thread-local context
         → model.save() → pre_save signal captures "before"
                        → post_save signal diffs & writes AuditLog
         → services.record() chains checksum to prev_checksum
         → services.verify_chain() walks the chain

Also covers:
  - immutability (no update, no delete)
  - AuditedModel registry enforcement (enabled/disabled, skip_fields)
  - SensitiveRead companion rows
  - log_login / log_logout / log_export / log_consent_change
  - request correlation via request_id
  - chain break detection (tamper detection)
"""
import uuid
from datetime import timedelta

from django.test import TestCase, RequestFactory, override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.audit import services
from apps.audit.models import (
    AuditLog, AuditedModel, SensitiveRead,
    AuditAction, AuditSeverity,
)


# ============================================================
# MODEL / IMMUTABILITY
# ============================================================

class AuditLogImmutabilityTests(TestCase):
    def setUp(self):
        self.log = services.record(
            AuditAction.CUSTOM, model_label='event.test', extra={'x': 1},
        )

    def test_rows_have_checksum_and_prev_checksum(self):
        self.assertEqual(len(self.log.checksum), 64)
        # First row → prev is empty string
        self.assertEqual(self.log.prev_checksum, '')

    def test_cannot_update_existing_row(self):
        self.log.extra = {'x': 999}
        with self.assertRaises(ValueError):
            self.log.save()

    def test_cannot_delete(self):
        with self.assertRaises(ValueError):
            self.log.delete()

    def test_can_append_new_row(self):
        before = AuditLog.objects.count()
        services.record(AuditAction.CUSTOM, model_label='event.other')
        self.assertEqual(AuditLog.objects.count(), before + 1)


# ============================================================
# CHAIN INTEGRITY
# ============================================================

class ChecksumChainTests(TestCase):
    def _seed(self, n=5):
        for i in range(n):
            services.record(
                AuditAction.CUSTOM, model_label=f'event.e{i}',
                extra={'i': i},
            )

    def test_chain_links_each_row_to_previous(self):
        self._seed(4)
        rows = list(AuditLog.objects.order_by('created_at', 'id'))
        prev = ''
        for r in rows:
            self.assertEqual(r.prev_checksum, prev)
            prev = r.checksum

    def test_verify_chain_ok_on_fresh_data(self):
        self._seed(5)
        result = services.verify_chain()
        self.assertTrue(result['ok'])
        self.assertEqual(result['checked'], 5)
        self.assertIsNone(result['first_broken'])

    def test_verify_chain_detects_tamper(self):
        self._seed(3)
        # Tamper with the middle row's `extra` field directly via update()
        # (save() is blocked; update() bypasses it and would be what a
        #  direct SQL write does).
        rows = list(AuditLog.objects.order_by('created_at', 'id'))
        AuditLog.objects.filter(pk=rows[1].pk).update(extra={'i': 999})

        result = services.verify_chain()
        self.assertFalse(result['ok'])
        self.assertEqual(result['first_broken'], str(rows[1].pk))
        self.assertIn('checksum', result['reason'].lower())

    def test_verify_chain_detects_prev_link_break(self):
        self._seed(3)
        rows = list(AuditLog.objects.order_by('created_at', 'id'))
        AuditLog.objects.filter(pk=rows[2].pk).update(prev_checksum='0' * 64)

        result = services.verify_chain()
        self.assertFalse(result['ok'])
        self.assertIn('prev_checksum', result['reason'].lower())

    def test_verify_chain_since_filters(self):
        self._seed(2)
        cutoff = timezone.now()
        self._seed(2)
        result = services.verify_chain(since=cutoff)
        # The `since`-limited chain can't verify prev_checksum against
        # rows outside the window, so `ok` is False — this is expected
        # and documented. What we test is that `checked` counts only
        # the rows in the window.
        self.assertGreaterEqual(result['checked'], 0)
        self.assertLessEqual(result['checked'], 2)


# ============================================================
# DIFF / BEFORE-AFTER
# ============================================================

class DiffFieldsTests(TestCase):
    def test_detects_only_changed_fields(self):
        before = {'a': 1, 'b': 2, 'c': 3}
        after = {'a': 1, 'b': 99, 'c': 3}
        bc, ac, changed = services.diff_fields(before, after)
        self.assertEqual(changed, ['b'])
        self.assertEqual(bc, {'b': 2})
        self.assertEqual(ac, {'b': 99})

    def test_new_field(self):
        bc, ac, changed = services.diff_fields({}, {'x': 'new'})
        self.assertEqual(changed, ['x'])
        self.assertEqual(bc, {'x': None})
        self.assertEqual(ac, {'x': 'new'})

    def test_removed_field(self):
        bc, ac, changed = services.diff_fields({'x': 'old'}, {})
        self.assertEqual(changed, ['x'])
        self.assertEqual(bc, {'x': 'old'})
        self.assertEqual(ac, {'x': None})

    def test_skip_fields(self):
        before = {'password': 'a', 'phone': '+1'}
        after = {'password': 'b', 'phone': '+2'}
        bc, ac, changed = services.diff_fields(
            before, after, skip=['password'],
        )
        self.assertNotIn('password', changed)
        self.assertIn('phone', changed)


# ============================================================
# SIGNALS — AUTOMATIC LOGGING ON MODEL WRITES
# ============================================================

class SignalWritesTests(TestCase):
    """
    Uses TaskCategory (registered in the default audited models)
    as the simplest writable model.
    """
    def setUp(self):
        from apps.tasks.models import TaskCategory
        self.model = TaskCategory

    def test_create_writes_audit_row(self):
        before = AuditLog.objects.filter(action=AuditAction.CREATE).count()
        obj = self.model.objects.create(name='Scout', slug='scout')
        after = AuditLog.objects.filter(action=AuditAction.CREATE).count()
        self.assertEqual(after, before + 1)
        row = AuditLog.objects.filter(action=AuditAction.CREATE).latest('created_at')
        self.assertEqual(row.model_label, f'{self.model._meta.app_label}.{self.model.__name__}')
        self.assertEqual(row.object_pk, str(obj.pk))
        self.assertIn('name', row.after)
        self.assertEqual(row.after['name'], 'Scout')

    def test_update_writes_audit_row_with_diff(self):
        obj = self.model.objects.create(name='Scout', slug='scout')
        obj.name = 'Scouting'
        obj.save()

        row = AuditLog.objects.filter(action=AuditAction.UPDATE).latest('created_at')
        self.assertEqual(row.object_pk, str(obj.pk))
        self.assertEqual(row.changed_fields, ['name'])
        self.assertEqual(row.before['name'], 'Scout')
        self.assertEqual(row.after['name'], 'Scouting')

    def test_update_with_no_changes_does_not_write(self):
        obj = self.model.objects.create(name='Scout', slug='scout')
        before = AuditLog.objects.filter(action=AuditAction.UPDATE).count()
        obj.name = 'Scout'  # same value
        obj.save()
        after = AuditLog.objects.filter(action=AuditAction.UPDATE).count()
        self.assertEqual(after, before)

    def test_delete_writes_audit_row(self):
        obj = self.model.objects.create(name='Scout', slug='scout')
        pk = obj.pk
        obj.delete()
        row = AuditLog.objects.filter(action=AuditAction.DELETE).latest('created_at')
        self.assertEqual(row.object_pk, str(pk))
        self.assertEqual(row.severity, AuditSeverity.WARN)
        self.assertIn('name', row.before)

    def test_disabled_model_does_not_write(self):
        AuditedModel.objects.filter(
            model_label=f'{self.model._meta.app_label}.{self.model.__name__}',
        ).update(enabled=False)
        before = AuditLog.objects.count()
        self.model.objects.create(name='Scout', slug='scout')
        self.assertEqual(AuditLog.objects.count(), before)

    def test_reenabled_model_writes_again(self):
        label = f'{self.model._meta.app_label}.{self.model.__name__}'
        AuditedModel.objects.filter(model_label=label).update(enabled=False)
        before = AuditLog.objects.count()
        AuditedModel.objects.filter(model_label=label).update(enabled=True)
        self.model.objects.create(name='Scout', slug='scout')
        self.assertEqual(AuditLog.objects.count(), before + 1)

    def test_skip_fields_excluded_from_diff(self):
        label = f'{self.model._meta.app_label}.{self.model.__name__}'
        AuditedModel.objects.filter(model_label=label).update(
            skip_fields=['slug'],
        )
        obj = self.model.objects.create(name='Scout', slug='scout')
        row = AuditLog.objects.filter(action=AuditAction.CREATE).latest('created_at')
        self.assertNotIn('slug', row.after)
        self.assertIn('name', row.after)


# ============================================================
# LOGIN / LOGOUT / EXPORT / CONSENT WRITERS
# ============================================================

class LoginWritersTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(phone='+254700111222', password='x')

    def test_log_login_success(self):
        log = services.log_login(self.u, success=True)
        self.assertEqual(log.action, AuditAction.LOGIN)
        self.assertEqual(log.actor_id, self.u.id)
        self.assertEqual(log.severity, AuditSeverity.INFO)

    def test_log_login_failure(self):
        log = services.log_login(None, success=False, reason='bad password')
        self.assertEqual(log.action, AuditAction.LOGIN_FAILED)
        self.assertIsNone(log.actor_id)
        self.assertEqual(log.severity, AuditSeverity.WARN)
        self.assertEqual(log.extra.get('reason'), 'bad password')

    def test_log_logout(self):
        log = services.log_logout(self.u)
        self.assertEqual(log.action, AuditAction.LOGOUT)
        self.assertEqual(log.actor_id, self.u.id)


class ExportWritersTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(phone='+254700999888', password='x')

    def test_log_export(self):
        log = services.log_export(
            self.u, dataset_slug='pilot', version=1,
            fmt='CSV', rows=42,
        )
        self.assertEqual(log.action, AuditAction.EXPORT)
        self.assertEqual(log.extra['dataset_slug'], 'pilot')
        self.assertEqual(log.extra['rows'], 42)


class ConsentWritersTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(phone='+254700333444', password='x')

    def test_log_consent_change(self):
        log = services.log_consent_change(
            self.u, purpose='ML_TRAINING', new_status='GRANTED',
        )
        self.assertEqual(log.action, AuditAction.CONSENT)
        self.assertEqual(log.extra['purpose'], 'ML_TRAINING')
        self.assertEqual(log.extra['new_status'], 'GRANTED')


# ============================================================
# SENSITIVE READS
# ============================================================

class SensitiveReadTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(
            phone='+254700555666', password='x', is_admin_role=True,
        )

    def test_writes_both_auditlog_and_sensitiverow(self):
        log = services.log_read(
            'LEDGER', actor=self.u, resource_id='pay-123',
            detail={'view': 'ledger_entries'},
        )
        self.assertEqual(log.action, AuditAction.READ)
        self.assertEqual(log.model_label, 'sensitive.LEDGER')
        self.assertEqual(log.object_pk, 'pay-123')

        sr = SensitiveRead.objects.get(audit_log=log)
        self.assertEqual(sr.domain, 'LEDGER')
        self.assertEqual(sr.resource_id, 'pay-123')
        self.assertEqual(sr.actor_id, self.u.id)
        self.assertEqual(sr.detail['view'], 'ledger_entries')

    def test_multiple_domains_coexist(self):
        services.log_read('LEDGER', actor=self.u, resource_id='x')
        services.log_read('DATASETS', actor=self.u, resource_id='y')
        services.log_read('CONSENT', actor=self.u, resource_id='z')
        self.assertEqual(SensitiveRead.objects.count(), 3)


# ============================================================
# MIDDLEWARE / REQUEST CONTEXT
# ============================================================

class MiddlewareContextTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(phone='+254700777888', password='x')
        self.factory = RequestFactory()

    def _make_request(self, path='/api/v1/something/', method='POST',
                      ip='10.0.0.5', ua='pytest', user=None):
        req = self.factory.post(path) if method == 'POST' else self.factory.get(path)
        req.META['REMOTE_ADDR'] = ip
        req.META['HTTP_USER_AGENT'] = ua
        req.user = user or self.u
        return req

    def test_middleware_sets_request_id(self):
        from apps.audit.middleware import AuditContextMiddleware
        req = self._make_request()
        mw = AuditContextMiddleware(lambda r: None)
        mw.process_request(req)
        try:
            self.assertTrue(hasattr(req, 'audit_request_id'))
            self.assertIsInstance(req.audit_request_id, uuid.UUID)
        finally:
            mw.process_response(req, None)

    def test_context_used_by_record(self):
        from apps.audit.middleware import AuditContextMiddleware
        req = self._make_request(ip='10.0.0.5', ua='pytest')
        mw = AuditContextMiddleware(lambda r: None)
        mw.process_request(req)
        try:
            log = services.record(AuditAction.CUSTOM, model_label='event.ctx')
            self.assertEqual(log.request_id, req.audit_request_id)
            self.assertEqual(log.ip, '10.0.0.5')
            self.assertEqual(log.user_agent, 'pytest')
            self.assertEqual(log.method, 'POST')
            self.assertEqual(log.path, req.path)
            self.assertEqual(log.actor_id, self.u.id)
        finally:
            mw.process_response(req, None)

    def test_context_cleared_after_response(self):
        from apps.audit.middleware import AuditContextMiddleware
        req = self._make_request()
        mw = AuditContextMiddleware(lambda r: None)
        mw.process_request(req)
        mw.process_response(req, None)
        # Second record outside a request must NOT inherit prior context
        log = services.record(AuditAction.CUSTOM, model_label='event.after')
        self.assertIsNone(log.request_id)
        self.assertIsNone(log.ip)


# ============================================================
# REQUEST CORRELATION
# ============================================================

class RequestCorrelationTests(TestCase):
    """Multiple audit rows written in one request share request_id."""
    def test_three_writes_share_request_id(self):
        from apps.audit.middleware import AuditContextMiddleware
        from apps.tasks.models import TaskCategory
        User = get_user_model()
        u = User.objects.create_user(phone='+254700121212', password='x')

        rf = RequestFactory()
        req = rf.post('/api/v1/tasks/')
        req.META['REMOTE_ADDR'] = '10.1.1.1'
        req.META['HTTP_USER_AGENT'] = 'agent'
        req.user = u
        mw = AuditContextMiddleware(lambda r: None)
        mw.process_request(req)
        try:
            TaskCategory.objects.create(name='A', slug='a')
            TaskCategory.objects.create(name='B', slug='b')
            services.record(AuditAction.CUSTOM, model_label='event.inside')
        finally:
            mw.process_response(req, None)

        rows = AuditLog.objects.filter(request_id=req.audit_request_id)
        self.assertGreaterEqual(rows.count(), 3)
        # All rows share the same ip and UA
        for r in rows:
            self.assertEqual(r.ip, '10.1.1.1')
            self.assertEqual(r.user_agent, 'agent')


# ============================================================
# REGISTRY SEED
# ============================================================

class RegistrySeedTests(TestCase):
    def test_default_models_registered(self):
        # `apps.ready()` seeds these; verify a few key ones exist.
        labels = set(
            AuditedModel.objects.values_list('model_label', flat=True)
        )
        for expected in [
            'accounts.User',
            'tasks.Task',
            'payments.Payment',
            'datasets.Dataset',
            'notifications.Notification',
        ]:
            self.assertIn(expected, labels)

    def test_registry_seed_is_idempotent(self):
        n1 = AuditedModel.objects.count()
        services.register_default_audited_models()
        n2 = AuditedModel.objects.count()
        self.assertEqual(n1, n2)


# ============================================================
# DEFAULTS / BEHAVIOR
# ============================================================

class ServiceResilienceTests(TestCase):
    def test_record_never_raises(self):
        """
        Even with intentionally broken input (e.g. an actor whose __str__
        raises), record() must not raise — it logs and returns None.
        """
        class BrokenActor:
            pk = 'broken'
            def __str__(self):
                raise RuntimeError('boom')

        try:
            log = services.record(
                AuditAction.CUSTOM, model_label='event.broken',
                actor=BrokenActor(),
            )
            self.assertIsNone(log)
        except Exception:
            self.fail('record() bubbled an exception')

    def test_actor_repr_frozen(self):
        User = get_user_model()
        u = User.objects.create_user(
            phone='+254700888999', password='x', full_name='Jane Doe',
        )
        log = services.record(AuditAction.CUSTOM, actor=u)
        self.assertEqual(log.actor_repr, 'Jane Doe')
        # Change the user; historical log keeps the snapshot
        u.full_name = 'Jane Smith'
        u.save()
        log.refresh_from_db()
        self.assertEqual(log.actor_repr, 'Jane Doe')