"""
Celery-compatible task stubs. Safe to import when Celery is disabled —
they simply execute synchronously in-process when .delay() is unavailable.
"""
from .inference import run_job as _run_job, enqueue_job


def run_inference_job(job_id):
    return _run_job(job_id)


def queue_inference_for_submission(submission, model_version):
    job, created = enqueue_job(submission, model_version)
    # In prod: run_inference_job.delay(str(job.id))
    run_inference_job(str(job.id))
    return job


# ------------------------------------------------------------------
# If/when Celery is enabled, replace the above with:
#
# from celery import shared_task
# @shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
# def run_inference_job(self, job_id):
#     return _run_job(job_id)
# ------------------------------------------------------------------