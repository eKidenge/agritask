"""
Tests for apps.datasets.consent.

Covers grant/revoke/check, expiry sweep, bulk_check, consented_user_ids,
the Q-filter helper, and the per-user consent matrix.
"""
from datetime import timedelta

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.datasets import consent
from apps.datasets.models import ConsentRecord, ConsentPurpose, ConsentStatus


class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u1 = User.objects.create_user(phone='+254700000001', password='x')
        self.u2 = User.objects.create_user(phone='+254700000002', password='x')


class GrantTests(_Base):
    def test_creates_record(self):
        r = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        self.assertEqual(r.status, ConsentStatus.GRANTED)
        self.assertEqual(r.purpose, ConsentPurpose.ML_TRAINING)
        self.assertEqual(r.version, 'v1')

    def test_idempotent_when_already_granted(self):
        r1 = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        r2 = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        self.assertEqual(r1.id, r2.id)
        self.assertEqual(ConsentRecord.objects.count(), 1)

    def test_new_version_creates_new_row(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING, version='v1')
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING, version='v2')
        self.assertEqual(ConsentRecord.objects.count(), 2)

    def test_statement_text_hashed_into_evidence(self):
        r = consent.grant(
            self.u1, ConsentPurpose.RESEARCH,
            statement_text='I agree to research use.',
        )
        self.assertIn('statement_sha256', r.evidence)
        self.assertEqual(len(r.evidence['statement_sha256']), 64)

    def test_expires_at_stored(self):
        exp = timezone.now() + timedelta(days=30)
        r = consent.grant(self.u1, ConsentPurpose.ML_TRAINING, expires_at=exp)
        self.assertIsNotNone(r.expires_at)


class RevokeTests(_Base):
    def test_revoke_marks_record(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        n = consent.revoke(self.u1, ConsentPurpose.ML_TRAINING, reason='changed mind')
        self.assertEqual(n, 1)
        r = ConsentRecord.objects.get(user=self.u1)
        self.assertEqual(r.status, ConsentStatus.REVOKED)
        self.assertIsNotNone(r.revoked_at)
        self.assertIn('changed mind', r.notes)

    def test_revoke_specific_version(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING, version='v1')
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING, version='v2')
        n = consent.revoke(self.u1, ConsentPurpose.ML_TRAINING, version='v1')
        self.assertEqual(n, 1)
        self.assertEqual(
            ConsentRecord.objects.filter(status=ConsentStatus.GRANTED).count(), 1,
        )

    def test_revoke_nonexistent_is_noop(self):
        n = consent.revoke(self.u1, ConsentPurpose.ML_TRAINING)
        self.assertEqual(n, 0)


class CheckTests(_Base):
    def test_true_when_granted(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        self.assertTrue(consent.check(self.u1, ConsentPurpose.ML_TRAINING))

    def test_false_when_never_granted(self):
        self.assertFalse(consent.check(self.u1, ConsentPurpose.ML_TRAINING))

    def test_false_after_revoke(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        consent.revoke(self.u1, ConsentPurpose.ML_TRAINING)
        self.assertFalse(consent.check(self.u1, ConsentPurpose.ML_TRAINING))

    def test_false_after_expiry(self):
        past = timezone.now() - timedelta(days=1)
        r = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        # Simulate an already-expired consent
        ConsentRecord.objects.filter(pk=r.pk).update(expires_at=past)
        self.assertFalse(consent.check(self.u1, ConsentPurpose.ML_TRAINING))

    def test_none_user_returns_false(self):
        self.assertFalse(consent.check(None, ConsentPurpose.ML_TRAINING))


class BulkCheckTests(_Base):
    def test_filters_to_consenters(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        result = consent.bulk_check([self.u1.id, self.u2.id],
                                    ConsentPurpose.ML_TRAINING)
        self.assertEqual(result, {self.u1.id})

    def test_expired_consent_excluded(self):
        r = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        ConsentRecord.objects.filter(pk=r.pk).update(
            expires_at=timezone.now() - timedelta(days=1),
        )
        result = consent.bulk_check([self.u1.id], ConsentPurpose.ML_TRAINING)
        self.assertEqual(result, set())


class ConsentedUserIdsTests(_Base):
    def test_returns_all_granted(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        consent.grant(self.u2, ConsentPurpose.ML_TRAINING)
        ids = consent.consented_user_ids(ConsentPurpose.ML_TRAINING)
        self.assertEqual(ids, {self.u1.id, self.u2.id})

    def test_ignores_other_purposes(self):
        consent.grant(self.u1, ConsentPurpose.RESEARCH)
        ids = consent.consented_user_ids(ConsentPurpose.ML_TRAINING)
        self.assertEqual(ids, set())


class ExpireStaleTests(_Base):
    def test_sweep_updates_expired(self):
        r = consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        ConsentRecord.objects.filter(pk=r.pk).update(
            expires_at=timezone.now() - timedelta(days=1),
        )
        n = consent.expire_stale()
        self.assertEqual(n, 1)
        r.refresh_from_db()
        self.assertEqual(r.status, ConsentStatus.EXPIRED)


class ConsentMatrixTests(_Base):
    def test_matrix_shape(self):
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING, version='v1')
        consent.grant(self.u1, ConsentPurpose.RESEARCH, version='v2')
        matrix = consent.consent_matrix_for_user(self.u1)
        self.assertIn(ConsentPurpose.ML_TRAINING, matrix)
        self.assertIn('v1', matrix[ConsentPurpose.ML_TRAINING])
        self.assertEqual(
            matrix[ConsentPurpose.ML_TRAINING]['v1']['status'],
            ConsentStatus.GRANTED,
        )


class DatasetFilterQTests(_Base):
    def test_matches_consenters(self):
        from apps.accounts.models import User
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        q = consent.dataset_user_filter_q([ConsentPurpose.ML_TRAINING])
        found = set(User.objects.filter(q).values_list('id', flat=True))
        self.assertIn(self.u1.id, found)
        self.assertNotIn(self.u2.id, found)

    def test_empty_purposes_matches_nothing(self):
        from apps.accounts.models import User
        consent.grant(self.u1, ConsentPurpose.ML_TRAINING)
        q = consent.dataset_user_filter_q([])
        self.assertEqual(User.objects.filter(q).count(), 0)