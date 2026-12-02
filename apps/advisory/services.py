"""
Public service surface for advisory — used by views, notifications, analytics.
"""
from django.db import transaction

from .models import (
    Advisory, AdvisoryStatus, AdvisoryTemplate, AdvisoryFeedback,
    RiskAssessment, WeatherSnapshot, WeatherAlert,
)
from .recommendations import (
    generate_for_inference, generate_generic_weather_advisory,
)
from .crop_health import verdict_for_submission
from .risk_analysis import assess_submission
from .weather import get_snapshot, forecast_window


@transaction.atomic
def generate_for_submission(submission, crop='', language='en'):
    """
    End-to-end: run rules over the latest inference result, generate generic
    weather advisory if nothing matched, then compute risk. Returns summary dict.
    """
    result = (submission.inference_jobs
              .filter(status='SUCCEEDED')
              .order_by('-finished_at')
              .first())
    inference_result = getattr(result, 'result', None) if result else None

    advisories = []
    run = None
    if inference_result:
        advisories, run = generate_for_inference(
            inference_result, submission, crop=crop, language=language
        )

    if not advisories:
        generic = generate_generic_weather_advisory(submission, crop=crop, language=language)
        if generic:
            advisories = [generic]

    risk = assess_submission(submission, crop=crop)
    return {
        'advisories': advisories,
        'generation_run': run,
        'risk': risk,
        'verdict': verdict_for_submission(submission),
    }


def mark_delivered(advisory_id):
    a = Advisory.objects.get(pk=advisory_id)
    a.mark_delivered()
    return a


def mark_actioned(advisory_id):
    a = Advisory.objects.get(pk=advisory_id)
    a.mark_actioned()
    return a


def dismiss(advisory_id):
    a = Advisory.objects.get(pk=advisory_id)
    a.mark_dismissed()
    return a


def record_feedback(advisory, user, outcome, rating=None, comment=''):
    fb, _ = AdvisoryFeedback.objects.update_or_create(
        advisory=advisory,
        defaults={
            'submitted_by': user,
            'outcome': outcome,
            'rating': rating,
            'comment': comment or '',
        },
    )
    return fb


def bulk_weather_for_county(county, days=3):
    """Convenience for analytics / dashboards."""
    snaps = WeatherSnapshot.objects.filter(
        county__iexact=county, forecast_date__gte=__import__('datetime').date.today()
    ).order_by('forecast_date')[:days]
    return list(snaps.prefetch_related('alerts'))