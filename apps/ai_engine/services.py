"""
Public service surface for ai_engine — used by views, quality app, advisory.
"""
from .models import (
    MLModel, ModelVersion, ModelTaskType, ModelStatus,
    InferenceJob, InferenceResult, ActiveLearningSample, ALStatus,
)
from .inference import enqueue_job, run_job
from .active_learning import pending_samples, label_sample, stats_by_model


def ensure_model(name, task_type, crop='', description=''):
    obj, _ = MLModel.objects.get_or_create(
        name=name,
        defaults={'task_type': task_type, 'crop': crop, 'description': description},
    )
    return obj


def create_version(model, version, labels, metrics=None, weights_path='', sha256=''):
    mv, _ = ModelVersion.objects.get_or_create(
        model=model, version=version,
        defaults={
            'labels': labels or [],
            'metrics': metrics or {},
            'weights_path': weights_path,
            'weights_sha256': sha256 or '',
            'status': ModelStatus.STAGING,
        },
    )
    return mv


def run_inference_now(submission, task_type=None, crop=''):
    """
    Convenience: pick active version for task_type, enqueue, run synchronously.
    Returns dict with job/result info.
    """
    from .model_registry import active_version_for
    version = active_version_for(task_type, crop=crop) if task_type else None
    if not version:
        return {'error': 'no_active_model'}
    job, created = enqueue_job(submission, version)
    result = run_job(job.id)
    return {
        'job_id': str(job.id),
        'created': created,
        'status': job.status,
        'result_id': str(result.id) if result else None,
        'predictions': result.predictions if result else [],
    }


__all__ = [
    'ensure_model', 'create_version', 'run_inference_now',
    'enqueue_job', 'run_job',
    'pending_samples', 'label_sample', 'stats_by_model',
]