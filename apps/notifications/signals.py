"""
Optional: subscribe to domain events via Django signals.
Kept lightweight here — wiring is done explicitly from services apps
(tasks, payments, advisory, workers) so dispatch() is only called once per event.
"""
# This module is a no-op stub today. Add receivers here when the emitting apps
# add `post_save` or custom signals in future refactors.