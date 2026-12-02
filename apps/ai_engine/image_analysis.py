"""
Image classifier entry point (used by disease/pest detection).
"""
from .preprocessing import preprocess_image_file
from .postprocessing import top_k
from .model_registry import get_predictor, eligible_submission_file


def analyze_submission_image(submission, model_version):
    """
    Returns dict:
      { 'predictions': [{label, confidence}], 'meta': {...} }
    """
    sf = eligible_submission_file(submission, 'IMAGE')
    if not sf:
        return {'predictions': [], 'meta': {'error': 'no_image_file'}}

    img, meta = preprocess_image_file(sf.file)
    predictor = get_predictor(model_version)
    raw = predictor.predict({'size': meta['original_size']})
    preds = top_k(raw.get('probabilities', []), model_version.labels, k=3)
    return {'predictions': preds, 'meta': meta}