"""
Celery-compatible stubs. Synchronous today; swap to @shared_task in prod.
"""
from .services import send_queued, retry_failed
from .digest import run_all_digests


def flush_queue():
    return send_queued()


def retry_failures():
    return retry_failed()


def build_digests():
    return run_all_digests()