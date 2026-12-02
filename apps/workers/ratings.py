"""
Worker rating helpers. The model already exposes
`WorkerProfile.recalculate_rating()`; these wrappers exist so any
caller (views, tasks, external admin) can submit-and-recompute in one
place and stay consistent.
"""
from django.db import transaction
from django.db.models import Avg

from .models import WorkerProfile, WorkerRating


@transaction.atomic
def submit_rating(*, worker, rater, score, task_id=None, comment=''):
    """
    Create or update a rating for (worker, rater, task_id) and
    recompute the worker's aggregate.
    """
    score = int(score)
    if not (1 <= score <= 5):
        raise ValueError('score must be between 1 and 5')

    rating, _ = WorkerRating.objects.update_or_create(
        worker=worker, rater=rater, task_id=task_id,
        defaults={'score': score, 'comment': comment},
    )
    worker.recalculate_rating()
    return rating


def summary_for_worker(worker):
    qs = WorkerRating.objects.filter(worker=worker)
    return {
        'count': qs.count(),
        'average': float(qs.aggregate(a=Avg('score'))['a'] or 0),
        'last_5': list(
            qs.order_by('-created_at')[:5].values('score', 'comment', 'created_at')
        ),
    }