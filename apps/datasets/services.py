"""
Dataset orchestration.

Key entry points:
  - build_submissions_dataset(...) → DatasetVersion with manifest
  - request_export(version, format, level) → ExportJob (runs immediately
    in this MVP; swap to Celery when available)
  - download_export(job, user, ip, ua) → (path, filename) after logging
"""
import hashlib
import json
import logging
from datetime import datetime

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.accounts.models import User
from apps.submissions.models import Submission

from .models import (
    Dataset, DatasetVersion, DatasetStatus, ExportJob, ExportFormat,
    ExportStatus, AnonymizationLevel, AccessTier, DatasetAccessLog,
    DataSource, ProvenanceNode,
)
from . import consent, provenance, exports

logger = logging.getLogger(__name__)


# ============================================================
# DATASET CRUD
# ============================================================

def create_dataset(*, name, slug, owner=None, source_types=None,
                   required_purposes=None, access_tier=AccessTier.INTERNAL,
                   anonymization_level=AnonymizationLevel.PSEUDONYMIZE,
                   description='', license='', citation=''):
    return Dataset.objects.create(
        name=name, slug=slug, owner=owner, description=description,
        source_types=source_types or [], required_purposes=required_purposes or [],
        access_tier=access_tier, anonymization_level=anonymization_level,
        license=license, citation=citation,
    )


# ============================================================
# BUILD A VERSION FROM SUBMISSIONS
# ============================================================

def _row_from_submission(s: Submission):
    """Flatten a Submission into a dict for export. Only real fields."""
    return {
        'submission_id': str(s.id),
        'task_id': str(s.task_id),
        'worker_id': str(s.worker_id),
        'user_id': str(s.worker.user_id),
        'phone': getattr(s.worker.user, 'phone', ''),
        'full_name': getattr(s.worker.user, 'full_name', ''),
        'verdict': s.verdict,
        'submitted_at': s.submitted_at.isoformat() if s.submitted_at else '',
        'latitude': getattr(s, 'latitude', None),
        'longitude': getattr(s, 'longitude', None),
        'notes': getattr(s, 'notes', '') or '',
    }


def _hash_rows(rows):
    """Streaming sha256 of jsonl rows."""
    h = hashlib.sha256()
    n = 0
    for r in rows:
        h.update(json.dumps(r, sort_keys=True, default=str).encode('utf-8'))
        h.update(b'\n')
        n += 1
    return h.hexdigest(), n


def _submissions_queryset(dataset, start=None, end=None):
    qs = Submission.objects.select_related('worker__user', 'task').all()
    if start:
        qs = qs.filter(submitted_at__gte=start)
    if end:
        qs = qs.filter(submitted_at__lte=end)

    # Consent gate: only include users who granted the required purposes.
    required = dataset.required_purposes or []
    if required:
        allowed = consent.consented_user_ids(required[0])
        for p in required[1:]:
            allowed &= consent.consented_user_ids(p)
        qs = qs.filter(worker__user_id__in=allowed)
    return qs


@transaction.atomic
def build_submissions_dataset(dataset, *, built_by=None, start=None, end=None,
                              notes=''):
    """
    Build a new DatasetVersion from Submissions.
    Enforces consent, records provenance, stores manifest.
    """
    assert dataset.source_types and 'SUBMISSIONS' in dataset.source_types, \
        'dataset must declare SUBMISSIONS as a source'

    version = DatasetVersion.objects.create(
        dataset=dataset, number=dataset.next_version_number(),
        status=DatasetStatus.BUILDING, built_by=built_by,
    )

    qs = _submissions_queryset(dataset, start=start, end=end)
    rows = [_row_from_submission(s) for s in qs]
    sha256, n = _hash_rows(rows)

    # Provenance: one SOURCE node for submissions
    src = provenance.attach_source(
        version, 'SUBMISSIONS',
        rows=n, sha256=sha256,
        spec={'start': str(start or ''), 'end': str(end or '')},
    )

    consent_check = {
        'required_purposes': dataset.required_purposes,
        'consented_users': len(
            consent.consented_user_ids(dataset.required_purposes[0])
        ) if dataset.required_purposes else None,
    }

    # Provenance: anonymization node
    anon_node = provenance.attach_transform(
        version,
        node_type=ProvenanceNode.NodeType.ANONYMIZE,
        label=f"anonymize:{dataset.anonymization_level}",
        parents=[src],
        spec={'level': dataset.anonymization_level},
    )

    manifest, dag_hash = provenance.compute_manifest(
        version,
        sources_summary={'SUBMISSIONS': {'rows': n, 'sha256': sha256}},
        filters={'start': str(start or ''), 'end': str(end or '')},
        consent_check=consent_check,
        anonymization=dataset.anonymization_level,
        totals={'rows': n, 'size_bytes': 0},
    )

    version.manifest = manifest
    version.row_count = n
    version.status = DatasetStatus.READY
    version.built_at = timezone.now()
    version.notes = notes
    version.save()

    dataset.status = DatasetStatus.READY
    dataset.save(update_fields=['status', 'updated_at'])
    return version


# ============================================================
# EXPORT
# ============================================================

def _rows_for_export(version):
    """Re-generate the row iterable from the same query the version used."""
    ds = version.dataset
    if 'SUBMISSIONS' in (ds.source_types or []):
        filters = (version.manifest or {}).get('filters', {})
        start = filters.get('start') or None
        end = filters.get('end') or None
        qs = _submissions_queryset(ds, start=start or None, end=end or None)
        for s in qs.iterator(chunk_size=500):
            yield _row_from_submission(s)
        return
    raise ValueError(f'no exporter for sources {ds.source_types}')


def request_export(version, *, fmt=ExportFormat.CSV,
                   level=None, requested_by=None):
    """
    Create + run an ExportJob synchronously. To make async later,
    replace the run_export call with a Celery task dispatch.
    """
    if version.status not in (DatasetStatus.READY, DatasetStatus.FROZEN):
        raise ValueError(f'version {version.number} is not exportable ({version.status})')

    job = ExportJob.objects.create(
        version=version,
        format=fmt,
        anonymization=level or version.dataset.anonymization_level,
        requested_by=requested_by,
        status=ExportStatus.QUEUED,
    )
    exports.run_export(job, _rows_for_export(version))
    return job


def download_export(job, *, user=None, ip=None, user_agent=''):
    """
    Verify integrity, log the access, return (absolute_path, download_name).
    """
    if job.status != ExportStatus.COMPLETED:
        raise PermissionDenied(f'export not ready ({job.status})')

    if not exports.verify_export(job):
        raise PermissionDenied('export integrity check failed')

    DatasetAccessLog.objects.create(
        dataset=job.version.dataset, version=job.version, export=job,
        user=user, action=DatasetAccessLog.Action.DOWNLOAD,
        ip=ip, user_agent=(user_agent or '')[:500],
    )
    from django.conf import settings
    from pathlib import Path
    path = Path(settings.MEDIA_ROOT) / job.file_path
    download_name = f"{job.version.dataset.slug}_v{job.version.number}.{job.format.lower()}"
    return str(path), download_name


# ============================================================
# ACCESS GUARD
# ============================================================

def can_access_dataset(user, dataset):
    """Public reads are allowed for PUBLIC datasets; INTERNAL requires admin."""
    if dataset.access_tier == AccessTier.PUBLIC:
        return True
    if user is None or not user.is_authenticated:
        return False
    if getattr(user, 'is_admin_role', False):
        return True
    return dataset.owner_id == user.id


def log_view(dataset, *, user=None, ip=None, user_agent=''):
    DatasetAccessLog.objects.create(
        dataset=dataset, user=user,
        action=DatasetAccessLog.Action.VIEW,
        ip=ip, user_agent=(user_agent or '')[:500],
    )