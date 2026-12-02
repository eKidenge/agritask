"""
Thin orchestration used by views; heavy lifting lives in
crops.py / seasons.py / locations.py / observations.py.
"""
from . import crops, seasons, locations, observations


def bootstrap_all():
    """Idempotent seed of crops, seasons, counties. Safe to call repeatedly."""
    crops.seed_staples()
    seasons.seed_kenya_2026()
    locations.seed_common_counties()


__all__ = ['crops', 'seasons', 'locations', 'observations', 'bootstrap_all']