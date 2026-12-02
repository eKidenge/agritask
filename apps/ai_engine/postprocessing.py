"""
Turn raw model output into API-friendly structures: top-k, bboxes, labels.
"""
def top_k(probabilities, labels, k=3):
    """
    probabilities: list[float] aligned with labels.
    Returns [{"label": str, "confidence": float}, ...] top-k.
    """
    if not probabilities or not labels:
        return []
    paired = list(zip(labels, probabilities))
    paired.sort(key=lambda t: t[1], reverse=True)
    return [{'label': lbl, 'confidence': round(float(p), 4)} for lbl, p in paired[:k]]


def clamp_bbox(box, width, height):
    """Ensure [x1,y1,x2,y2] in pixel space stays inside image."""
    x1, y1, x2, y2 = box
    x1 = max(0, min(int(x1), width))
    y1 = max(0, min(int(y1), height))
    x2 = max(0, min(int(x2), width))
    y2 = max(0, min(int(y2), height))
    if x2 <= x1:
        x2 = min(width, x1 + 1)
    if y2 <= y1:
        y2 = min(height, y1 + 1)
    return [x1, y1, x2, y2]


def normalize_scores(predictions):
    """Normalize a list of predictions to sum to 1 (safe for floats)."""
    total = sum(p.get('confidence', 0) for p in predictions) or 1.0
    for p in predictions:
        p['confidence'] = round(p.get('confidence', 0) / total, 4)
    return predictions