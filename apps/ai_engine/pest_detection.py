from .models import ModelTaskType
from .model_registry import active_version_for
from .image_analysis import analyze_submission_image


def detect_pest(submission, crop=''):
    version = active_version_for(ModelTaskType.PEST_DETECTION, crop=crop)
    if not version:
        return {'error': 'no_active_model', 'predictions': []}
    return analyze_submission_image(submission, version)