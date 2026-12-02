"""
Confidence gating: decides whether an inference result is auto-accepted or
needs active learning.
"""
from .models import ConfidenceThreshold


def get_threshold(model, label=''):
    t = ConfidenceThreshold.objects.filter(model=model, label=label).first()
    if t:
        return t
    return ConfidenceThreshold.objects.filter(model=model, label='').first()


def evaluate(result_predictions, model):
    """
    result_predictions: [{"label": ..., "confidence": ...}, ...] sorted top-first
    Returns (decision, reason):
      decision ∈ {"accept", "review"}
    """
    if not result_predictions:
        return 'review', 'no_predictions'

    top1 = result_predictions[0]
    top2_conf = result_predictions[1]['confidence'] if len(result_predictions) > 1 else 0.0

    threshold = get_threshold(model, label=top1['label']) or get_threshold(model)
    min_conf = threshold.min_confidence if threshold else 0.75
    min_gap = threshold.min_top2_gap if threshold else 0.15

    if top1['confidence'] < min_conf:
        return 'review', 'low_confidence'
    if (top1['confidence'] - top2_conf) < min_gap:
        return 'review', 'close_top2'
    return 'accept', 'ok'