import uuid


def new_uuid():
    return uuid.uuid4()


def safe_str(value, *, max_len=200):
    return str(value or '')[:max_len]