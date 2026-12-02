"""
Celery-compatible stubs. Synchronous today; swap .delay() in prod.
"""
from .services import generate_for_submission


def generate_advisory_for_submission(submission_id, crop='', language='en'):
    from apps.submissions.models import Submission
    try:
        sub = Submission.objects.get(pk=submission_id)
    except Submission.DoesNotExist:
        return None
    return generate_for_submission(sub, crop=crop, language=language)


# ------------------------------------------------------------------
# When Celery is enabled:
# from celery import shared_task
# @shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
# def generate_advisory_for_submission(self, submission_id, crop='', language='en'):
#     ...
# ------------------------------------------------------------------