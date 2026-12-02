"""
Audio classification: stub predicts from byte length + sha. Real impl loads wav2vec/YAMNet.
"""
from .models import ModelTaskType
from .model_registry import active_version_for, get_predictor, eligible_submission_file
from .preprocessing import preprocess_audio_file
from .postprocessing import top_k


def analyze_submission_audio(submission):
    version = active_version_for(ModelTaskType.AUDIO_CLASSIFICATION)
    if not version:
        return {'error': 'no_active_model', 'predictions': []}
    sf = eligible_submission_file(submission, 'AUDIO')
    if not sf:
        return {'error': 'no_audio_file', 'predictions': []}
    payload = preprocess_audio_file(sf.file)
    predictor = get_predictor(version)
    raw = predictor.predict({'len': payload['length_bytes'], 'sr': payload['sample_rate']})
    preds = top_k(raw.get('probabilities', []), version.labels, k=3)
    return {'predictions': preds, 'meta': {'sample_rate': payload['sample_rate']}}