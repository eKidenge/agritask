"""
Helpers for the human-labeling queue: list pending, label, stats.
"""
from django.db.models import Count
from .models import ActiveLearningSample, ALStatus


def pending_samples(model_version=None, limit=100):
    qs = ActiveLearningSample.objects.filter(status=ALStatus.PENDING)
    if model_version:
        qs = qs.filter(model_version=model_version)
    return qs.order_by('created_at')[:limit]


def label_sample(sample_id, label, user=None, note=''):
    sample = ActiveLearningSample.objects.get(pk=sample_id)
    return sample.label(label, user=user, note=note)


def stats_by_model():
    return (
        ActiveLearningSample.objects
        .values('model_version__model__name', 'status')
        .annotate(count=Count('id'))
        .order_by('model_version__model__name', 'status')
    )