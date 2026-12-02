"""
Export materialization. Handles CSV, JSONL, and Parquet.

Design constraints:
  - Row-by-row streaming where possible (bounded memory).
  - Every export goes through anonymization.apply_rows.
  - Every export verifies provenance before writing.
  - Returns sha256 so the manifest and download can be verified.
"""
import csv
import hashlib
import io
import json
import logging
import os
from pathlib import Path
from typing import Iterable

from django.conf import settings
from django.utils import timezone

from .models import ExportJob, ExportFormat, ExportStatus
from . import anonymization, provenance

logger = logging.getLogger(__name__)

EXPORT_DIR_NAME = 'datasets_exports'


# ============================================================
# PATHS
# ============================================================

def _export_root():
    root = Path(settings.MEDIA_ROOT) / EXPORT_DIR_NAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def _path_for(job):
    ext = {'CSV': 'csv', 'JSONL': 'jsonl', 'PARQUET': 'parquet'}[job.format]
    fname = f"ds_{job.version.dataset.slug}_v{job.version.number}_{job.id}.{ext}"
    return _export_root() / fname


# ============================================================
# SERIALIZATION
# ============================================================

def _serialize_csv(rows: Iterable[dict], fh):
    writer = None
    n = 0
    for r in rows:
        if writer is None:
            writer = csv.DictWriter(fh, fieldnames=list(r.keys()))
            writer.writeheader()
        writer.writerow(r)
        n += 1
    return n


def _serialize_jsonl(rows: Iterable[dict], fh):
    n = 0
    for r in rows:
        fh.write(json.dumps(r, default=str))
        fh.write('\n')
        n += 1
    return n


def _serialize_parquet(rows: Iterable[dict], fh):
    """
    Parquet requires materialization. Only used when the row set is
    already bounded (aggregated exports). Caller is expected to know.
    """
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise RuntimeError(
            'Parquet export requires pyarrow. Install with: pip install pyarrow'
        )
    materialized = list(rows)
    if not materialized:
        # write empty file
        fh.write(b'')
        return 0
    table = pa.Table.from_pylist(materialized)
    pq.write_table(table, fh)
    return len(materialized)


SERIALIZERS = {
    ExportFormat.CSV: _serialize_csv,
    ExportFormat.JSONL: _serialize_jsonl,
    ExportFormat.PARQUET: _serialize_parquet,
}


# ============================================================
# JOB RUNNER
# ============================================================

def run_export(job: ExportJob, rows: Iterable[dict]):
    """
    Execute an ExportJob against a row iterable. Caller is responsible
    for producing `rows` under the correct filters and consent checks.
    """
    job.status = ExportStatus.RUNNING
    job.started_at = timezone.now()
    job.save(update_fields=['status', 'started_at'])

    try:
        # Provenance sanity check
        expected = (job.version.manifest or {}).get('provenance', {}).get('dag_hash')
        if expected:
            provenance.verify(job.version, expected)

        if not anonymization.policy_is_allowed(
            job.anonymization, job.version.dataset.access_tier
        ):
            raise ValueError(
                f'anonymization {job.anonymization} not allowed for '
                f'access tier {job.version.dataset.access_tier}'
            )

        rows_iter = anonymization.apply_rows(
            rows,
            level=job.anonymization,
            dataset_slug=job.version.dataset.slug,
        )

        path = _path_for(job)
        hasher = hashlib.sha256()
        n = 0

        if job.format == ExportFormat.PARQUET:
            buf = io.BytesIO()
            n = SERIALIZERS[ExportFormat.PARQUET](rows_iter, buf)
            data = buf.getvalue()
            hasher.update(data)
            with open(path, 'wb') as f:
                f.write(data)
        else:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                n = SERIALIZERS[job.format](rows_iter, f)
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 20), b''):
                    hasher.update(chunk)

        size = os.path.getsize(path)
        job.file_path = str(path.relative_to(settings.MEDIA_ROOT))
        job.file_size_bytes = size
        job.row_count = n
        job.sha256 = hasher.hexdigest()
        job.status = ExportStatus.COMPLETED
        job.completed_at = timezone.now()
        job.save()
        return job

    except Exception as e:
        logger.exception('export failed: %s', job.id)
        job.status = ExportStatus.FAILED
        job.error = str(e)[:2000]
        job.completed_at = timezone.now()
        job.save(update_fields=['status', 'error', 'completed_at'])
        return job


def verify_export(job: ExportJob):
    """
    Re-hash the file on disk and confirm it matches job.sha256.
    Used before download.
    """
    if not job.file_path:
        return False
    path = Path(settings.MEDIA_ROOT) / job.file_path
    if not path.exists():
        return False
    hasher = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            hasher.update(chunk)
    return hasher.hexdigest() == job.sha256