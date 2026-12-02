"""
Loads and caches model instances. In stub mode, returns a deterministic fake predictor
so the whole pipeline runs without heavy ML deps.
"""
import hashlib
import random

from django.conf import settings

from .models import MLModel, ModelVersion, ModelStatus, ModelTaskType


_CACHE = {}  # (model_version_id) -> predictor


class StubPredictor:
    """
    Deterministic pseudo-predictor: hashes the input, maps to labels.
    Good enough for tests & demo.
    """
    def __init__(self, labels, seed=0):
        self.labels = list(labels or ['unknown'])
        self.seed = seed

    def predict(self, payload):
        h = hashlib.sha256()
        if isinstance(payload, dict):
            h.update(repr(sorted(payload.items(), key=lambda x: str(x[0]))).encode())
        else:
            h.update(str(payload).encode())
        digest = h.hexdigest()
        rnd = random.Random(int(digest[:8], 16) ^ self.seed)
        n = len(self.labels)
        probs = [rnd.random() for _ in range(n)]
        total = sum(probs) or 1.0
        probs = [p / total for p in probs]
        return {'probabilities': probs}


def get_predictor(model_version: ModelVersion):
    """Return a predictor object for a ModelVersion (cached)."""
    key = str(model_version.id)
    if key in _CACHE:
        return _CACHE[key]

    labels = model_version.labels or ['unknown']
    seed = int(model_version.weights_sha256[:8], 16) if model_version.weights_sha256 else 0
    predictor = StubPredictor(labels=labels, seed=seed)
    _CACHE[key] = predictor
    return predictor


def clear_cache():
    _CACHE.clear()


def active_version_for(task_type, crop=''):
    """Return the ACTIVE ModelVersion for a (task_type, crop) pair, or None."""
    qs = MLModel.objects.filter(task_type=task_type, is_active=True)
    if crop:
        qs = qs.filter(crop__iexact=crop)
    for m in qs:
        v = m.active_version()
        if v:
            return v
    return None


def eligible_submission_file(submission, file_type='IMAGE'):
    """Pick the first submission file matching the requested type."""
    return submission.files.filter(file_type=file_type).order_by('created_at').first()