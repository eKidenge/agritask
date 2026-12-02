"""
Crop-health verdict: combines submission label + inference + quality into a
single verdict the farmer sees on the dashboard.
"""
from .models import (
    Advisory, SeverityLevel, AdvisoryPriority,
)


def verdict_for_submission(submission):
    """
    Returns dict:
      {
        'verdict': 'healthy' | 'disease' | 'pest' | 'uncertain',
        'severity': 'NONE'|'LOW'|'MODERATE'|'SEVERE'|'CRITICAL',
        'confidence': 0.0..1.0,
        'advisory_count': int,
        'headline': str,
      }
    """
    label = (submission.label_value or '').lower()
    advisories = list(submission.advisories.all())

    if label in ('healthy', 'good', 'ok'):
        return {
            'verdict': 'healthy',
            'severity': SeverityLevel.NONE,
            'confidence': 0.9,
            'advisory_count': len(advisories),
            'headline': 'Crop appears healthy.',
        }

    # Pull top severity from advisories
    order = {'CRITICAL': 5, 'SEVERE': 4, 'MODERATE': 3, 'LOW': 2, 'NONE': 1}
    top = max(advisories, key=lambda a: order.get(a.severity, 0), default=None)
    if top:
        return {
            'verdict': 'disease' if top.category == 'DISEASE' else
                       'pest' if top.category == 'PEST' else 'issue',
            'severity': top.severity,
            'confidence': top.detected_confidence or 0.0,
            'advisory_count': len(advisories),
            'headline': top.title,
        }
    return {
        'verdict': 'uncertain',
        'severity': SeverityLevel.LOW,
        'confidence': 0.0,
        'advisory_count': 0,
        'headline': 'We need a clearer photo or more info.',
    }