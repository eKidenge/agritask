"""
Core quality engine. Pure functions + orchestrator.

Kept separate from views so it can be triggered by:
  - the API (POST /quality/<submission_id>/run/)
  - a Celery task (async)
  - an admin action
  - a management command (bulk backfill)
"""
import math
from datetime import timedelta
from django.utils import timezone
from django.db import transaction

from PIL import Image
import imagehash

from apps.submissions.models import Submission, SubmissionStatus
from .models import (
    QualityCheck, QualityScore, QualityRule,
    CheckType, CheckStatus,
)


# ============================================================
# DEFAULT THRESHOLDS (overridable via QualityRule per category)
# ============================================================
DEFAULTS = {
    'max_gps_distance_km': 5.0,
    'max_gps_accuracy_m': 100.0,
    'max_phash_distance': 5,
    'min_image_width': 640,
    'min_image_height': 480,
    'min_file_size_kb': 30,
    'max_file_size_mb': 10,
    'min_sharpness': 40.0,        # Laplacian variance proxy
    'min_consensus_agreement': 0.60,
    'min_total_score': 60.0,
    'max_submission_age_hours': 72,
}


def get_threshold(category, name):
    """Look up a category-specific rule; fall back to DEFAULTS."""
    if category:
        rule = QualityRule.objects.filter(
            category=category, rule_name=name, is_active=True
        ).first()
        if rule:
            return rule.value
    return DEFAULTS.get(name)


# ============================================================
# INDIVIDUAL CHECKS
# ============================================================
def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def check_gps(submission):
    """Compare worker GPS to task GPS."""
    task = submission.task
    if not (task.latitude and task.longitude):
        return _mk(submission, CheckType.GPS, CheckStatus.SKIPPED,
                   detail='Task has no GPS coordinates.', is_blocking=False)
    if not (submission.worker_lat and submission.worker_lng):
        return _mk(submission, CheckType.GPS, CheckStatus.FAILED,
                   detail='Submission has no worker GPS.')
    dist_km = haversine_km(task.latitude, task.longitude,
                           submission.worker_lat, submission.worker_lng)
    max_km = get_threshold(task.category, 'max_gps_distance_km')
    max_acc = get_threshold(task.category, 'max_gps_accuracy_m')

    if dist_km > max_km:
        return _mk(submission, CheckType.GPS, CheckStatus.FAILED,
                   score=dist_km,
                   detail=f'Distance {dist_km:.2f} km exceeds limit {max_km} km.',
                   raw={'distance_km': dist_km, 'limit_km': max_km})
    if submission.gps_accuracy_m and submission.gps_accuracy_m > max_acc:
        return _mk(submission, CheckType.GPS, CheckStatus.WARNING,
                   score=dist_km,
                   detail=f'GPS accuracy {submission.gps_accuracy_m:.0f} m is poor (>{max_acc} m).',
                   raw={'distance_km': dist_km, 'accuracy_m': submission.gps_accuracy_m},
                   is_blocking=False)
    return _mk(submission, CheckType.GPS, CheckStatus.PASSED,
               score=dist_km,
               detail=f'Within {dist_km:.2f} km of task location.',
               raw={'distance_km': dist_km})


def check_duplicate(submission):
    """Compare this submission's image hashes against other submissions on the same task."""
    files = submission.files.filter(file_type='IMAGE')
    if not files.exists():
        return _mk(submission, CheckType.DUPLICATE, CheckStatus.SKIPPED,
                   detail='No image files to compare.', is_blocking=False)

    this_hashes = [f.phash for f in files if f.phash]
    if not this_hashes:
        # try to compute from the file
        for f in files:
            try:
                f.phash = str(imagehash.phash(Image.open(f.file)))
                f.save(update_fields=['phash'])
                this_hashes.append(f.phash)
            except Exception:
                pass
    if not this_hashes:
        return _mk(submission, CheckType.DUPLICATE, CheckStatus.SKIPPED,
                   detail='Could not compute image hash.', is_blocking=False)

    max_dist = get_threshold(submission.task.category, 'max_phash_distance')
    others = submission.task.submissions.exclude(pk=submission.pk) \
        .exclude(status__in=[SubmissionStatus.REJECTED, SubmissionStatus.INVALID]) \
        .prefetch_related('files')

    for other in others:
        for of in other.files.filter(file_type='IMAGE'):
            if not of.phash:
                continue
            for h in this_hashes:
                try:
                    dist = imagehash.hex_to_hash(h) - imagehash.hex_to_hash(of.phash)
                except Exception:
                    continue
                if dist < max_dist:
                    return _mk(submission, CheckType.DUPLICATE, CheckStatus.FAILED,
                               score=dist,
                               detail=f'Image is too similar to submission {other.id} (hamming={dist}).',
                               raw={'duplicate_of': str(other.id), 'hamming': dist})

    return _mk(submission, CheckType.DUPLICATE, CheckStatus.PASSED,
               detail='No duplicates found.')


def check_image_quality(submission):
    """Size, dimensions, sharpness (Laplacian variance proxy)."""
    files = submission.files.filter(file_type='IMAGE')
    if not files.exists():
        return _mk(submission, CheckType.IMAGE_QUALITY, CheckStatus.SKIPPED,
                   detail='No image files.', is_blocking=False)

    min_w = get_threshold(submission.task.category, 'min_image_width')
    min_h = get_threshold(submission.task.category, 'min_image_height')
    min_size_kb = get_threshold(submission.task.category, 'min_file_size_kb')
    max_size_mb = get_threshold(submission.task.category, 'max_file_size_mb')
    min_sharp = get_threshold(submission.task.category, 'min_sharpness')

    issues = []
    worst_sharp = None
    for f in files:
        if f.size_bytes < min_size_kb * 1024:
            issues.append(f'{f.original_name}: file too small (<{min_size_kb} KB).')
        if f.size_bytes > max_size_mb * 1024 * 1024:
            issues.append(f'{f.original_name}: file too large (>{max_size_mb} MB).')
        if f.width and f.height and (f.width < min_w or f.height < min_h):
            issues.append(f'{f.original_name}: dimensions {f.width}x{f.height} below {min_w}x{min_h}.')
        # sharpness
        try:
            img = Image.open(f.file).convert('L')
            # simple Laplacian variance proxy
            import numpy as np
            arr = np.asarray(img, dtype=float)
            lap = np.abs(np.diff(arr, axis=0)).var() + np.abs(np.diff(arr, axis=1)).var()
            if worst_sharp is None or lap < worst_sharp:
                worst_sharp = float(lap)
        except Exception:
            pass

    if worst_sharp is not None and worst_sharp < min_sharp:
        issues.append(f'Blurry image (sharpness {worst_sharp:.1f} < {min_sharp}).')

    if issues:
        return _mk(submission, CheckType.IMAGE_QUALITY, CheckStatus.FAILED,
                   score=worst_sharp,
                   detail='; '.join(issues),
                   raw={'issues': issues, 'sharpness': worst_sharp})
    return _mk(submission, CheckType.IMAGE_QUALITY, CheckStatus.PASSED,
               score=worst_sharp, detail='Image quality OK.')


def check_metadata(submission):
    """Check that GPS + client_created_at + at least one file exist."""
    missing = []
    if not (submission.worker_lat and submission.worker_lng):
        missing.append('worker GPS')
    if not submission.client_created_at:
        missing.append('client_created_at')
    if not submission.files.exists():
        missing.append('files')
    if missing:
        return _mk(submission, CheckType.METADATA, CheckStatus.WARNING,
                   detail='Missing: ' + ', '.join(missing),
                   is_blocking=False)
    return _mk(submission, CheckType.METADATA, CheckStatus.PASSED,
               detail='Metadata complete.', is_blocking=False)


def check_consensus(submission):
    """
    If ≥3 other submissions exist on the same task, check agreement on label_value.
    """
    peers = Submission.objects.filter(task=submission.task) \
        .exclude(pk=submission.pk) \
        .exclude(status__in=[SubmissionStatus.REJECTED, SubmissionStatus.INVALID])
    n = peers.count()
    if n < 3:
        return _mk(submission, CheckType.CONSENSUS, CheckStatus.SKIPPED,
                   detail=f'Only {n} peer submissions; need 3+.', is_blocking=False)
    if not submission.label_value:
        return _mk(submission, CheckType.CONSENSUS, CheckStatus.SKIPPED,
                   detail='No label_value to compare.', is_blocking=False)

    same = peers.filter(label_value=submission.label_value).count()
    agreement = same / n
    min_agree = get_threshold(submission.task.category, 'min_consensus_agreement')
    if agreement < min_agree:
        return _mk(submission, CheckType.CONSENSUS, CheckStatus.WARNING,
                   score=agreement,
                   detail=f'Agreement {agreement:.0%} below {min_agree:.0%}.',
                   raw={'agreement': agreement, 'n': n},
                   is_blocking=False)
    return _mk(submission, CheckType.CONSENSUS, CheckStatus.PASSED,
               score=agreement,
               detail=f'Agreement {agreement:.0%} ({same}/{n}).',
               raw={'agreement': agreement, 'n': n},
               is_blocking=False)


# ============================================================
# HELPERS
# ============================================================
def _mk(submission, ctype, status, *, score=None, detail='', raw=None, is_blocking=True):
    return QualityCheck.objects.create(
        submission=submission,
        check_type=ctype,
        status=status,
        score=score,
        detail=detail,
        raw_data=raw or {},
        is_blocking=is_blocking,
    )


CHECK_WEIGHTS = {
    CheckType.GPS: 30,
    CheckType.DUPLICATE: 25,
    CheckType.IMAGE_QUALITY: 25,
    CheckType.METADATA: 10,
    CheckType.CONSENSUS: 10,
}


def compute_score(checks):
    """Weighted 0–100 score. Failed/Skipped don't contribute; warnings contribute half."""
    total_weight = 0
    earned = 0
    for c in checks:
        w = CHECK_WEIGHTS.get(c.check_type, 10)
        total_weight += w
        if c.status == CheckStatus.PASSED:
            earned += w
        elif c.status == CheckStatus.WARNING:
            earned += w * 0.5
        elif c.status == CheckStatus.SKIPPED:
            earned += w * 0.8   # skipped = not penalized heavily
        # FAILED contributes 0
    return round((earned / total_weight) * 100, 1) if total_weight else 0.0


# ============================================================
# ORCHESTRATOR
# ============================================================
@transaction.atomic
def run_quality_pipeline(submission):
    """
    Run all checks, store QualityCheck rows, compute QualityScore,
    and advance the submission + task status accordingly.
    Returns the QualityScore.
    """
    # Clear previous auto-checks (keep manual)
    submission.quality_checks.filter(check_type__in=[
        CheckType.GPS, CheckType.DUPLICATE, CheckType.IMAGE_QUALITY,
        CheckType.METADATA, CheckType.CONSENSUS,
    ]).delete()

    checks = [
        check_gps(submission),
        check_duplicate(submission),
        check_image_quality(submission),
        check_metadata(submission),
        check_consensus(submission),
    ]

    total = compute_score(checks)
    blocking = sum(1 for c in checks if c.status == CheckStatus.FAILED and c.is_blocking)
    warnings = sum(1 for c in checks if c.status == CheckStatus.WARNING)
    min_total = get_threshold(submission.task.category, 'min_total_score')
    passed = blocking == 0 and total >= min_total

    by_type = {c.check_type: c.status for c in checks}
    score, _ = QualityScore.objects.update_or_create(
        submission=submission,
        defaults={
            'total_score': total,
            'is_passed': passed,
            'blocking_failures': blocking,
            'warnings': warnings,
            'gps_status': by_type.get(CheckType.GPS, ''),
            'duplicate_status': by_type.get(CheckType.DUPLICATE, ''),
            'image_status': by_type.get(CheckType.IMAGE_QUALITY, ''),
            'consensus_status': by_type.get(CheckType.CONSENSUS, ''),
            'computed_at': timezone.now(),
        },
    )

    # Update submission status
    if passed:
        submission.status = SubmissionStatus.VALIDATED
    else:
        submission.status = SubmissionStatus.INVALID
        submission.rejection_reason = '; '.join(
            c.detail for c in checks if c.status == CheckStatus.FAILED and c.is_blocking
        )[:1000]
    submission.save(update_fields=['status', 'rejection_reason', 'updated_at'])

    return score