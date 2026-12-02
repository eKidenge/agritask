"""
Risk scoring: combines inference severity, weather alerts, and location history
into a 0–100 score for a submission.
"""
from datetime import timedelta
from django.db.models import Avg
from django.utils import timezone

from apps.submissions.models import Submission
from .models import (
    Advisory, RiskAssessment, SeverityLevel, WeatherSnapshot,
)


SEVERITY_WEIGHT = {
    SeverityLevel.NONE: 0,
    SeverityLevel.LOW: 10,
    SeverityLevel.MODERATE: 25,
    SeverityLevel.SEVERE: 40,
    SeverityLevel.CRITICAL: 55,
}


def _weather_component(lat, lng, county=''):
    if not (lat and lng):
        return 0, {}
    snaps = WeatherSnapshot.objects.filter(
        latitude__range=(lat - 0.1, lat + 0.1),
        longitude__range=(lng - 0.1, lng + 0.1),
        forecast_date__gte=timezone.now().date(),
    ).prefetch_related('alerts')
    score = 0
    factors = {}
    for s in snaps:
        for a in s.alerts.all():
            w = {'HEAVY_RAIN': 15, 'DROUGHT': 20, 'FROST': 20,
                 'HEAT_STRESS': 15, 'WIND': 10, 'HUMIDITY': 10}.get(a.alert_type, 5)
            score = max(score, w)  # take worst, not sum
            factors[a.alert_type] = w
    return score, factors


def _history_component(submission):
    """Look at recent submissions from the same worker in the same county."""
    county = submission.task.county if submission.task else ''
    if not county:
        return 0, {}
    since = timezone.now() - timedelta(days=30)
    recent = Submission.objects.filter(
        task__county=county, synced_at__gte=since,
    ).exclude(pk=submission.pk)
    if not recent.exists():
        return 0, {'county_submissions_30d': 0}
    bad = recent.filter(label_value__in=['disease', 'pest', 'blight', 'rust']).count()
    ratio = bad / max(recent.count(), 1)
    score = min(20, int(ratio * 25))
    return score, {'county_submissions_30d': recent.count(), 'bad_ratio': round(ratio, 2)}


def assess_submission(submission, crop=''):
    """
    Compute and persist a RiskAssessment for a submission.
    Returns the RiskAssessment.
    """
    advisories = list(submission.advisories.all())
    disease_score = 0
    for a in advisories:
        disease_score = max(disease_score, SEVERITY_WEIGHT.get(a.severity, 0))

    weather_score, weather_factors = _weather_component(
        submission.worker_lat, submission.worker_lng,
        submission.task.county if submission.task else '',
    )
    history_score, hist_factors = _history_component(submission)

    total = min(100, disease_score + weather_score + history_score)
    severity = RiskAssessment.band_for(total)

    if severity in (SeverityLevel.SEVERE, SeverityLevel.CRITICAL):
        rec = ('High risk detected — dispatch a scout within 48 hours, '
               'isolate affected plants, and consider protective spraying.')
    elif severity == SeverityLevel.MODERATE:
        rec = 'Moderate risk — monitor daily; follow the advisories on your dashboard.'
    else:
        rec = 'Low risk — keep routine monitoring.'

    ra, _ = RiskAssessment.objects.update_or_create(
        submission=submission,
        defaults={
            'task': submission.task,
            'county': submission.task.county if submission.task else '',
            'ward': submission.task.ward if submission.task else '',
            'crop': crop,
            'score': total,
            'severity': severity,
            'factors': {
                'disease': disease_score,
                'weather': weather_score,
                'history': history_score,
                **weather_factors,
                **hist_factors,
            },
            'recommendation': rec,
            'computed_at': timezone.now(),
            'valid_until': timezone.now() + timedelta(days=3),
        },
    )
    return ra