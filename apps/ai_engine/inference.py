"""
Orchestrator: runs an InferenceJob end-to-end, persists InferenceResult,
optionally creates an ActiveLearningSample if confidence is low.
"""
from django.db import transaction
from django.utils import timezone

from .models import (
    InferenceJob, InferenceResult, InferenceStatus, ModelTaskType,
    ActiveLearningSample, ALStatus,
)
from .confidence import evaluate
from .disease_detection import detect_disease
from .pest_detection import detect_pest
from .audio_analysis import analyze_submission_audio
from .image_analysis import analyze_submission_image


def _run_for_job(job: InferenceJob):
    version = job.model_version
    task_type = version.model.task_type

    if task_type == ModelTaskType.DISEASE_DETECTION:
        out = detect_disease(job.submission, crop=version.model.crop)
    elif task_type == ModelTaskType.PEST_DETECTION:
        out = detect_pest(job.submission, crop=version.model.crop)
    elif task_type == ModelTaskType.AUDIO_CLASSIFICATION:
        out = analyze_submission_audio(job.submission)
    elif task_type == ModelTaskType.IMAGE_CLASSIFICATION:
        out = analyze_submission_image(job.submission, version)
    else:
        out = analyze_submission_image(job.submission, version)

    if out.get('error'):
        raise RuntimeError(out['error'])
    return out


@transaction.atomic
def run_job(job_id):
    """
    Executes the job synchronously. In production this is called from a Celery task.
    Returns the InferenceResult.
    """
    try:
        job = InferenceJob.objects.select_for_update().get(pk=job_id)
    except InferenceJob.DoesNotExist:
        return None

    if job.status == InferenceStatus.SUCCEEDED:
        return getattr(job, 'result', None)

    job.mark_running()
    started = timezone.now()
    try:
        out = _run_for_job(job)
    except Exception as e:
        job.mark_failed(str(e))
        return None

    predictions = out.get('predictions') or []
    latency_ms = int((timezone.now() - started).total_seconds() * 1000)
    top = predictions[0] if predictions else {'label': '', 'confidence': 0.0}

    result = InferenceResult.objects.create(
        job=job,
        top_label=top.get('label', ''),
        top_confidence=float(top.get('confidence', 0.0)),
        predictions=predictions,
        raw_output=out.get('meta') or {},
        latency_ms=latency_ms,
    )
    job.mark_succeeded()

    # Confidence gate → maybe active learning
    decision, reason = evaluate(predictions, job.model_version.model)
    if decision == 'review':
        ActiveLearningSample.objects.get_or_create(
            submission=job.submission,
            model_version=job.model_version,
            inference_job=job,
            defaults={
                'reason': reason,
                'status': ALStatus.PENDING,
                'suggested_label': top.get('label', ''),
                'suggested_confidence': float(top.get('confidence', 0.0)),
            },
        )
    return result


def enqueue_job(submission, model_version, user=None):
    """
    Idempotent job creation. Does NOT run inference — call run_job() after.
    """
    job, created = InferenceJob.objects.get_or_create(
        submission=submission,
        model_version=model_version,
        defaults={'status': InferenceStatus.QUEUED},
    )
    return job, created