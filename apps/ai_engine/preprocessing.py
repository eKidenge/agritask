"""
Image/audio preprocessing helpers. Pure functions — no DB, no model loading.
The actual transforms are stubbed with PIL so the app runs without torch/tf.
"""
from PIL import Image


DEFAULT_SIZE = (224, 224)


def load_image_from_path(path):
    return Image.open(path).convert('RGB')


def resize_and_normalize(img, size=DEFAULT_SIZE):
    """
    Returns a dict of arrays (still PIL-friendly) for the stub model.
    Real impl would return a numpy/torch tensor.
    """
    img = img.resize(size)
    # Normalize to 0..1 (stub)
    pixels = list(img.getdata())
    arr = [[[p[0] / 255.0, p[1] / 255.0, p[2] / 255.0] for p in row]
           for row in _chunk(pixels, size[0])] if False else None
    return {'image': img, 'size': size}


def _chunk(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def preprocess_image_file(django_file, size=DEFAULT_SIZE):
    """Django FileField → resized PIL image + metadata."""
    django_file.seek(0)
    img = Image.open(django_file).convert('RGB')
    meta = {'original_size': img.size, 'target_size': size}
    img = img.resize(size)
    return img, meta


def preprocess_audio_file(django_file, sr=16000):
    """
    Stub: returns file bytes + sampling rate. Real impl would decode to a waveform.
    """
    django_file.seek(0)
    data = django_file.read()
    django_file.seek(0)
    return {'bytes': data, 'sample_rate': sr, 'length_bytes': len(data)}