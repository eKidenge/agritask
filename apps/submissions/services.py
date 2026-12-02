"""
Business logic for submissions: file handling, integrity checks, idempotency.
Kept separate from views so it can be reused by the quality app and admin actions.
"""
import hashlib
from django.db import transaction
from PIL import Image
from .models import (
    Submission, SubmissionFile, SubmissionMetadata, SubmissionStatus,
    compute_sha256,
)


MAX_IMAGE_BYTES = 10 * 1024 * 1024      # 10 MB
MAX_AUDIO_BYTES = 25 * 1024 * 1024      # 25 MB
MAX_FILES_PER_SUBMISSION = 10


class SubmissionError(Exception):
    pass


def _validate_size(file_obj, file_type):
    limit = MAX_IMAGE_BYTES if file_type == 'IMAGE' else MAX_AUDIO_BYTES
    if file_obj.size > limit:
        raise SubmissionError(
            f"{file_type} file exceeds {limit // (1024*1024)} MB."
        )


def _populate_file_metadata(sf: SubmissionFile):
    """Compute size, sha256, image dimensions (if image)."""
    sf.size_bytes = sf.file.size
    sf.sha256 = compute_sha256(sf.file)
    if sf.file_type == 'IMAGE':
        try:
            img = Image.open(sf.file)
            sf.width, sf.height = img.size
        except Exception:
            pass
    sf.save(update_fields=['size_bytes', 'sha256', 'width', 'height'])


@transaction.atomic
def create_submission(*, worker, task, payload, files=None, file_types=None,
                      metadata_payload=None):
    """
    Idempotent create. If a submission with the same client_uuid exists,
    returns it (and does NOT duplicate files).
    """
    client_uuid = payload['client_uuid']

    existing = Submission.objects.filter(client_uuid=client_uuid).first()
    if existing:
        return existing, False   # (submission, created)

    if Submission.objects.filter(task=task, worker=worker,
                                 status__in=['ACCEPTED', 'UNDER_REVIEW', 'VALIDATED']).exists():
        raise SubmissionError('You already have an active submission for this task.')

    sub = Submission.objects.create(
        client_uuid=client_uuid,
        task=task,
        worker=worker,
        label_value=payload.get('label_value', ''),
        notes=payload.get('notes', ''),
        data=payload.get('data') or {},
        worker_lat=payload.get('worker_lat'),
        worker_lng=payload.get('worker_lng'),
        gps_accuracy_m=payload.get('gps_accuracy_m'),
        client_created_at=payload.get('client_created_at'),
        offline_attempts=payload.get('offline_attempts', 1),
        status=SubmissionStatus.SYNCED,
    )

    if metadata_payload:
        SubmissionMetadata.objects.create(submission=sub, **metadata_payload)

    files = files or []
    file_types = file_types or ['IMAGE'] * len(files)
    if len(files) > MAX_FILES_PER_SUBMISSION:
        raise SubmissionError(f'Max {MAX_FILES_PER_SUBMISSION} files.')

    for f, ftype in zip(files, file_types):
        _validate_size(f, ftype)
        sf = SubmissionFile.objects.create(
            submission=sub,
            file_type=ftype,
            file=f,
            original_name=f.name[:255],
        )
        _populate_file_metadata(sf)

    return sub, True


def add_file_to_submission(*, submission, file_obj, file_type):
    """Attach a single file after the submission already exists."""
    if submission.files.count() >= MAX_FILES_PER_SUBMISSION:
        raise SubmissionError(f'Max {MAX_FILES_PER_SUBMISSION} files.')
    _validate_size(file_obj, file_type)
    sf = SubmissionFile.objects.create(
        submission=submission,
        file_type=file_type,
        file=file_obj,
        original_name=file_obj.name[:255],
    )
    _populate_file_metadata(sf)
    return sf


def set_submission_status(submission, new_status, reason=''):
    if new_status not in SubmissionStatus.values:
        raise SubmissionError(f'Invalid status {new_status}')
    submission.status = new_status
    submission.rejection_reason = reason or submission.rejection_reason
    submission.save(update_fields=['status', 'rejection_reason', 'updated_at'])
    return submission