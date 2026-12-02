"""
Disease detection: thin wrapper around image_analysis with disease-specific
post-processing (e.g. map to advisory rules).
"""
from .models import ModelTaskType
from .model_registry import active_version_for
from .image_analysis import analyze_submission_image


def detect_disease(submission, crop=''):
    version = active_version_for(ModelTaskType.DISEASE_DETECTION, crop=crop)
    if not version:
        return {'error': 'no_active_model', 'predictions': []}
    return analyze_submission_image(submission, version)