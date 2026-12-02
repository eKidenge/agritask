"""
Tests for apps.datasets.services and apps.datasets.exports.

The pipeline under test:

  Dataset → build_submissions_dataset() → DatasetVersion (with manifest)
          → request_export() → ExportJob (COMPLETED)
          → download_export() → file + access log

Also covers:
  - provenance DAG hash matching
  - anonymization policy enforcement
  - SHA-256 integrity
  - CSV, JSONL, and (optionally) PARQUET serialization
"""
import hashlib
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.tasks.models import Task, TaskCategory, TaskStatus
from apps.workers.models import WorkerProfile
from apps.submissions.models import Submission
from apps.datasets import services, consent, exports
from apps.datasets.models import (
    Dataset, DatasetVersion, DatasetStatus, ExportJob, ExportFormat,
    ExportStatus, AnonymizationLevel, AccessTier, DatasetAccessLog,
    ConsentPurpose, DataSource,
)


TEMP_MEDIA = tempfile.mkdtemp(prefix='agritask_ds_')


@override_settings(MEDIA_ROOT=TEMP_MEDIA, DATASET_HASH_SALT='test-salt')
class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(
            phone='+254788000001', password='x', role='FARMER',
        )
        self.w1 = User.objects.create_user(
            phone='+254788000002', password='x', role='WORKER',
            full_name='Worker One',
        )
        self.w2 = User.objects.create_user(
            phone='+254788000003', password='x', role='WORKER',
            full_name='Worker Two',
        )
        self.wp1 = WorkerProfile.objects.create(user=self.w1)
        self.wp2 = WorkerProfile.objects.create(user=self.w2)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')
        self.task = Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.SUBMITTED,
            assigned_to=self.wp1,
        )
        # Two submissions (one per worker)
        Submission.objects.create(
            task=self.task, worker=self.wp1, verdict='APPROVED',
            submitted_at=timezone.now(),
        )
        Submission.objects.create(
            task=self.task, worker=self.wp2, verdict='PENDING',
            submitted_at=timezone.now(),
        )

    def _make_dataset(self, **kwargs):
        defaults = dict(
            name='Pilot', slug='pilot',
            source_types=[DataSource.SUBMISSIONS],
            required_purposes=[ConsentPurpose.ML_TRAINING],
            access_tier=AccessTier.INTERNAL,
            anonymization_level=AnonymizationLevel.PSEUDONYMIZE,
        )
        defaults.update(kwargs)
        return services.create_dataset(**defaults)


# ============================================================
# BUILD
# ============================================================

class BuildVersionTests(_Base):
    def test_without_consent_excludes_all(self):
        ds = self._make_dataset()
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        self.assertEqual(v.row_count, 0)
        self.assertEqual(v.status, DatasetStatus.READY)

    def test_with_consent_includes_those_users(self):
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        ds = self._make_dataset()
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        self.assertEqual(v.row_count, 1)

    def test_version_numbers_increment(self):
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        consent.grant(self.w2, ConsentPurpose.ML_TRAINING)
        ds = self._make_dataset()
        v1 = services.build_submissions_dataset(ds, built_by=self.farmer)
        v2 = services.build_submissions_dataset(ds, built_by=self.farmer)
        self.assertEqual(v1.number, 1)
        self.assertEqual(v2.number, 2)

    def test_manifest_contains_dag_hash(self):
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        ds = self._make_dataset()
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        self.assertIn('provenance', v.manifest)
        self.assertEqual(len(v.manifest['provenance']['dag_hash']), 64)
        self.assertEqual(
            v.manifest['anonymization'], AnonymizationLevel.PSEUDONYMIZE,
        )

    def test_provenance_nodes_created(self):
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        ds = self._make_dataset()
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        kinds = set(v.provenance_nodes.values_list('node_type', flat=True))
        self.assertIn('SOURCE', kinds)
        self.assertIn('ANONYMIZE', kinds)

    def test_requires_submissions_source(self):
        ds = self._make_dataset(source_types=[DataSource.OBSERVATIONS])
        with self.assertRaises(AssertionError):
            services.build_submissions_dataset(ds, built_by=self.farmer)


# ============================================================
# EXPORT
# ============================================================

class RequestExportTests(_Base):
    def setUp(self):
        super().setUp()
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        self.ds = self._make_dataset()
        self.version = services.build_submissions_dataset(self.ds, built_by=self.farmer)

    def test_csv_export_completes(self):
        job = services.request_export(
            self.version, fmt=ExportFormat.CSV, requested_by=self.farmer,
        )
        self.assertEqual(job.status, ExportStatus.COMPLETED)
        self.assertEqual(job.row_count, 1)
        self.assertGreater(job.file_size_bytes, 0)
        self.assertEqual(len(job.sha256), 64)

    def test_jsonl_export_completes(self):
        job = services.request_export(
            self.version, fmt=ExportFormat.JSONL, requested_by=self.farmer,
        )
        self.assertEqual(job.status, ExportStatus.COMPLETED)
        self.assertEqual(job.row_count, 1)

    def test_export_file_exists_and_has_identifier_pseudonymized(self):
        job = services.request_export(
            self.version, fmt=ExportFormat.CSV, requested_by=self.farmer,
        )
        path = Path(TEMP_MEDIA) / job.file_path
        self.assertTrue(path.exists())
        text = path.read_text()
        # Phone should be pseudonymized; raw phone must not appear.
        self.assertIn('ps_', text)
        self.assertNotIn('+254788000002', text)

    def test_sha256_matches_file(self):
        job = services.request_export(
            self.version, fmt=ExportFormat.CSV, requested_by=self.farmer,
        )
        path = Path(TEMP_MEDIA) / job.file_path
        h = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(h, job.sha256)

    def test_refuses_when_anon_policy_violates_tier(self):
        # PUBLIC + PSEUDONYMIZE is not allowed
        ds = self._make_dataset(
            name='Pub', slug='pub',
            access_tier=AccessTier.PUBLIC,
            anonymization_level=AnonymizationLevel.PSEUDONYMIZE,
        )
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        job = services.request_export(v, fmt=ExportFormat.CSV)
        self.assertEqual(job.status, ExportStatus.FAILED)
        self.assertIn('not allowed', job.error)

    def test_refuses_draft_version(self):
        v = DatasetVersion.objects.create(
            dataset=self.ds, number=99, status=DatasetStatus.DRAFT,
        )
        with self.assertRaises(ValueError):
            services.request_export(v, fmt=ExportFormat.CSV)

    def test_partner_tier_with_strip_pii_completes(self):
        ds = self._make_dataset(
            name='Pub2', slug='pub2',
            access_tier=AccessTier.PARTNER,
            anonymization_level=AnonymizationLevel.STRIP_PII,
        )
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        v = services.build_submissions_dataset(ds, built_by=self.farmer)
        job = services.request_export(v, fmt=ExportFormat.CSV)
        self.assertEqual(job.status, ExportStatus.COMPLETED)
        path = Path(TEMP_MEDIA) / job.file_path
        text = path.read_text()
        # STRIP_PII must have removed the phone column entirely
        self.assertNotIn('+254788000002', text)
        self.assertNotIn('ps_', text)   # no pseudonyms either


# ============================================================
# DOWNLOAD
# ============================================================

class DownloadTests(_Base):
    def setUp(self):
        super().setUp()
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        self.ds = self._make_dataset()
        self.version = services.build_submissions_dataset(self.ds, built_by=self.farmer)
        self.job = services.request_export(
            self.version, fmt=ExportFormat.CSV, requested_by=self.farmer,
        )

    def test_download_returns_path_and_name(self):
        path, name = services.download_export(self.job, user=self.farmer)
        self.assertTrue(Path(path).exists())
        self.assertTrue(name.endswith('.csv'))
        self.assertIn('pilot', name)

    def test_download_logs_access(self):
        before = DatasetAccessLog.objects.count()
        services.download_export(
            self.job, user=self.farmer,
            ip='127.0.0.1', user_agent='test',
        )
        self.assertEqual(DatasetAccessLog.objects.count(), before + 1)
        log = DatasetAccessLog.objects.latest('occurred_at')
        self.assertEqual(log.action, DatasetAccessLog.Action.DOWNLOAD)
        self.assertEqual(log.dataset_id, self.ds.id)

    def test_download_refuses_non_completed(self):
        self.job.status = ExportStatus.FAILED
        self.job.save(update_fields=['status'])
        with self.assertRaises(PermissionDenied):
            services.download_export(self.job, user=self.farmer)

    def test_download_detects_tampering(self):
        path = Path(TEMP_MEDIA) / self.job.file_path
        original = path.read_bytes()
        path.write_bytes(original + b'!tampered')
        with self.assertRaises(PermissionDenied):
            services.download_export(self.job, user=self.farmer)


# ============================================================
# ACCESS GUARD
# ============================================================

class AccessGuardTests(_Base):
    def test_admin_always_allowed(self):
        User = get_user_model()
        admin = User.objects.create_user(
            phone='+254788000099', password='x',
            role='ADMIN', is_admin_role=True,
        )
        ds = self._make_dataset(access_tier=AccessTier.INTERNAL)
        self.assertTrue(services.can_access_dataset(admin, ds))

    def test_public_dataset_visible_anonymously(self):
        ds = self._make_dataset(access_tier=AccessTier.PUBLIC)
        self.assertTrue(services.can_access_dataset(None, ds))

    def test_internal_hidden_from_non_owner(self):
        ds = self._make_dataset(access_tier=AccessTier.INTERNAL,
                                owner=None)
        self.assertFalse(services.can_access_dataset(self.w1, ds))

    def test_owner_can_access_internal(self):
        ds = self._make_dataset(access_tier=AccessTier.INTERNAL,
                                owner=self.w1)
        self.assertTrue(services.can_access_dataset(self.w1, ds))


# ============================================================
# INTEGRITY GUARD
# ============================================================

class IntegrityTests(_Base):
    def setUp(self):
        super().setUp()
        consent.grant(self.w1, ConsentPurpose.ML_TRAINING)
        self.ds = self._make_dataset()
        self.version = services.build_submissions_dataset(self.ds, built_by=self.farmer)
        self.job = services.request_export(
            self.version, fmt=ExportFormat.CSV, requested_by=self.farmer,
        )

    def test_verify_export_returns_true(self):
        self.assertTrue(exports.verify_export(self.job))

    def test_verify_export_returns_false_after_corruption(self):
        path = Path(TEMP_MEDIA) / self.job.file_path
        path.write_bytes(b'corrupted')
        self.assertFalse(exports.verify_export(self.job))