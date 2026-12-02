"""
Rule engine: maps an InferenceResult + weather + crop context to Advisories.
"""
from datetime import timedelta

from django.utils import timezone

from .models import (
    AdvisoryTemplate, Advisory, AdvisoryCategory, AdvisoryPriority,
    SeverityLevel, ConfidenceBand, AdvisoryStatus, AdvisoryGenerationRun,
)
from .weather import forecast_window


def _confidence_band(conf):
    if conf is None:
        return ConfidenceBand.LOW
    if conf >= 0.90:
        return ConfidenceBand.VERY_HIGH
    if conf >= 0.75:
        return ConfidenceBand.HIGH
    if conf >= 0.50:
        return ConfidenceBand.MEDIUM
    return ConfidenceBand.LOW


def _weather_adjustment(snapshots):
    """
    Returns (severity_bump, factor_summary).
    Heavy rain + high humidity raises disease/pest priority.
    """
    bump = 0
    tags = []
    for s in snapshots:
        for alert in s.alerts.all():
            if alert.alert_type == 'HEAVY_RAIN':
                bump = max(bump, 1); tags.append('rain')
            if alert.alert_type == 'HUMIDITY':
                bump = max(bump, 1); tags.append('humidity')
            if alert.alert_type == 'DROUGHT':
                bump = max(bump, 1); tags.append('dry')
            if alert.alert_type == 'FROST':
                bump = max(bump, 2); tags.append('frost')
    return min(bump, 2), tags


def _bump_severity(sev, bump):
    order = [SeverityLevel.NONE, SeverityLevel.LOW, SeverityLevel.MODERATE,
             SeverityLevel.SEVERE, SeverityLevel.CRITICAL]
    idx = order.index(sev) if sev in order else 2
    return order[min(len(order) - 1, idx + bump)]


def _bump_priority(pri, bump):
    order = [AdvisoryPriority.LOW, AdvisoryPriority.MEDIUM,
             AdvisoryPriority.HIGH, AdvisoryPriority.CRITICAL]
    idx = order.index(pri) if pri in order else 1
    return order[min(len(order) - 1, idx + bump)]


def generate_for_inference(inference_result, submission, crop='', language='en'):
    """
    Main entry point. Returns (advisories, run_log).
    Idempotent — if an advisory already exists for (submission, template), skip.
    """
    started = timezone.now()
    verdicts = []
    created = []
    skipped = 0

    predictions = inference_result.predictions or []
    if not predictions:
        predictions = [{
            'label': inference_result.top_label,
            'confidence': inference_result.top_confidence,
        }]

    # Weather context
    lat = submission.worker_lat
    lng = submission.worker_lng
    county = submission.task.county if submission.task else ''
    ward = submission.task.ward if submission.task else ''
    snaps = forecast_window(lat, lng, county=county, ward=ward, days=2) if (lat and lng) else []
    bump, weather_tags = _weather_adjustment(snaps)

    for pred in predictions:
        label = (pred.get('label') or '').strip()
        conf = float(pred.get('confidence') or 0.0)
        if not label:
            skipped += 1
            verdicts.append({'label': label, 'matched': False, 'reason': 'empty_label'})
            continue

        # Candidate templates: same trigger_label, crop matches (or blank), active
        qs = AdvisoryTemplate.objects.filter(
            trigger_label__iexact=label, is_active=True,
        )
        if crop:
            qs = qs.filter(crop__iexact=crop) | qs.filter(crop='')
        tmpl = qs.order_by('-version').first()

        if not tmpl:
            skipped += 1
            verdicts.append({'label': label, 'matched': False, 'reason': 'no_template'})
            continue
        if conf < tmpl.min_confidence:
            skipped += 1
            verdicts.append({
                'label': label, 'matched': False,
                'reason': f'confidence {conf:.2f} < {tmpl.min_confidence:.2f}',
            })
            continue

        # Dedupe: same submission + template → skip
        if Advisory.objects.filter(submission=submission, template=tmpl).exists():
            skipped += 1
            verdicts.append({'label': label, 'matched': False, 'reason': 'duplicate'})
            continue

        severity = _bump_severity(tmpl.severity, bump)
        priority = _bump_priority(tmpl.priority, bump)
        title, body = tmpl.effective_body(language)
        body = (body
                .replace('{{crop}}', crop or 'your crop')
                .replace('{{label}}', label)
                .replace('{{confidence}}', f'{conf:.0%}'))

        adv = Advisory.objects.create(
            submission=submission,
            task=submission.task,
            inference_result=inference_result,
            template=tmpl,
            category=tmpl.category,
            priority=priority,
            severity=severity,
            confidence_band=_confidence_band(conf),
            status=AdvisoryStatus.GENERATED,
            crop=crop,
            detected_label=label,
            detected_confidence=conf,
            title=title,
            body=body,
            actions=tmpl.actions,
            references=tmpl.references,
            language=language,
            valid_from=timezone.now(),
            valid_until=timezone.now() + timedelta(days=tmpl.validity_days),
        )
        created.append(adv)
        verdicts.append({'label': label, 'matched': True, 'template': tmpl.slug})

    duration_ms = int((timezone.now() - started).total_seconds() * 1000)
    run = AdvisoryGenerationRun.objects.create(
        submission=submission,
        inference_result=inference_result,
        triggered_count=len(created),
        skipped_count=skipped,
        rules_evaluated=verdicts + [{'weather_tags': weather_tags, 'bump': bump}],
        duration_ms=duration_ms,
    )
    return created, run


def generate_generic_weather_advisory(submission, crop='', language='en'):
    """
    When no inference is available, still emit a weather-based advisory if the
    forecast is severe. Returns Advisory or None.
    """
    lat = submission.worker_lat
    lng = submission.worker_lng
    if not (lat and lng):
        return None
    snaps = forecast_window(lat, lng, days=1)
    if not snaps:
        return None
    s = snaps[0]
    alerts = list(s.alerts.all())
    if not alerts:
        return None
    top = sorted(alerts, key=lambda a: {'CRITICAL': 4, 'SEVERE': 3, 'MODERATE': 2, 'LOW': 1, 'NONE': 0}[a.severity])[0]
    adv = Advisory.objects.create(
        submission=submission,
        task=submission.task,
        category=AdvisoryCategory.WEATHER,
        priority=AdvisoryPriority.HIGH if top.severity in ('SEVERE', 'CRITICAL') else AdvisoryPriority.MEDIUM,
        severity=top.severity,
        confidence_band=ConfidenceBand.HIGH,
        status=AdvisoryStatus.GENERATED,
        crop=crop,
        title=f"Weather alert: {top.get_alert_type_display()}",
        body=top.message or 'Check local forecast for details.',
        language=language,
        valid_until=timezone.now() + timedelta(days=2),
    )
    return adv