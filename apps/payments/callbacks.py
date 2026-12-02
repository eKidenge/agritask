"""
Thin wrappers so the views stay tiny. All heavy lifting lives in services.
"""
from . import services, mpesa


def on_stk(payload, raw_ok=True):
    return services.handle_stk_callback(payload, raw_ok=raw_ok)


def on_b2c_result(payload, raw_ok=True):
    return services.handle_b2c_result_callback(payload, raw_ok=raw_ok)


def on_b2c_timeout(payload, raw_ok=True):
    return services.handle_b2c_timeout_callback(payload, raw_ok=raw_ok)