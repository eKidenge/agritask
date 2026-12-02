"""
Task ↔ worker matching, calibrated to AgriTask's actual WorkerProfile
(workers.WorkerProfile: county, latitude, longitude, is_available,
 rating_avg, max_concurrent_tasks; WorkerSkill.category uses SkillCategory
 TextChoices).

Hard filters (from TaskRequirement):
  skill           worker must have the skill (case-insensitive, slug-tolerant)
  min_rating      worker.rating_avg ≥ value
  county          worker.county must equal value (if set)
  max_distance_km haversine(task, worker) ≤ value
  language        worker.languages must contain value (skipped if missing)

Soft score components (each 0..1, weighted; missing data → 0):
  proximity, reward_effort, priority, freshness, reliability
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Iterable, List, Optional, Tuple

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.text import slugify

from apps.workers.models import WorkerProfile

from .models import Task, TaskStatus


WEIGHTS = {
    'proximity': 0.30,
    'reward_effort': 0.20,
    'priority': 0.15,
    'freshness': 0.15,
    'reliability': 0.20,
}


@dataclass
class Candidate:
    worker: WorkerProfile
    score: float
    reasons: dict = field(default_factory=dict)


# ============================================================
# GEOMETRY
# ============================================================

def haversine_km(lat1, lng1, lat2, lng2) -> Optional[float]:
    """Great-circle distance in km. Returns None if any coord is missing."""
    if None in (lat1, lng1, lat2, lng2):
        return None
    try:
        lat1, lng1, lat2, lng2 = float(lat1), float(lng1), float(lat2), float(lng2)
    except (TypeError, ValueError):
        return None
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


# ============================================================
# NORMALIZERS
# ============================================================

def _as_str_set(value) -> set:
    """
    Normalize a RelatedManager / list / string into a lowercase set of
    slug-form strings.

    Handles WorkerSkill.category (e.g. 'CROP_SCOUTING' → 'crop-scouting'),
    .name, .slug, .value, and plain strings uniformly.
    """
    if value is None:
        return set()
    if hasattr(value, 'all') and callable(value.all):
        try:
            value = list(value.all())
        except Exception:
            return set()
    if isinstance(value, str):
        return {slugify(v) for v in value.split(',') if v.strip()}
    try:
        items = list(value)
    except TypeError:
        return set()
    out = set()
    for item in items:
        if item is None:
            continue
        if isinstance(item, str):
            out.add(slugify(item))
            continue
        for attr in ('category', 'name', 'slug', 'value', 'code', 'label'):
            v = getattr(item, attr, None)
            if isinstance(v, str) and v:
                out.add(slugify(v))
                break
    return {s for s in out if s}


def _skill_matches(required_skill: str, worker_skill_slugs: set) -> bool:
    """True if `required_skill` matches any worker skill slug."""
    if not required_skill:
        return False
    return slugify(required_skill) in worker_skill_slugs


# ============================================================
# HARD REQUIREMENTS
# ============================================================

def _worker_coords(worker) -> Tuple[Optional[float], Optional[float]]:
    return (
        getattr(worker, 'latitude', None),
        getattr(worker, 'longitude', None),
    )


def _worker_rating(worker) -> float:
    """Your model stores rating in `rating_avg` (FloatField)."""
    v = getattr(worker, 'rating_avg', None)
    if v is None:
        v = getattr(worker, 'avg_rating', None)
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def meets_requirements(task: Task, worker: WorkerProfile) -> Tuple[bool, List[str]]:
    """Enforce every TaskRequirement attached to `task`."""
    failures: List[str] = []
    worker_skills = _as_str_set(getattr(worker, 'skills', None))
    worker_langs = _as_str_set(getattr(worker, 'languages', None))
    worker_county = (getattr(worker, 'county', '') or '').lower()
    worker_rating = _worker_rating(worker)
    w_lat, w_lng = _worker_coords(worker)

    for r in task.requirements.all():
        kind = r.requirement_type
        val = r.value

        if kind == 'skill':
            if not _skill_matches(val, worker_skills):
                failures.append(f'missing skill: {val}')

        elif kind == 'min_rating':
            try:
                threshold = float(val)
            except ValueError:
                failures.append(f'invalid min_rating: {val}')
                continue
            if worker_rating < threshold:
                failures.append(f'rating {worker_rating} below {threshold}')

        elif kind == 'county':
            if worker_county != val.lower():
                failures.append(f'county mismatch: needs {val}')

        elif kind == 'max_distance_km':
            km = haversine_km(task.latitude, task.longitude, w_lat, w_lng)
            if km is None:
                failures.append('worker has no coordinates to compute distance')
                continue
            try:
                limit = float(val)
            except ValueError:
                failures.append(f'invalid max_distance_km: {val}')
                continue
            if km > limit:
                failures.append(f'{km:.1f} km exceeds {limit} km')

        elif kind == 'language':
            if not worker_langs:
                failures.append('worker has no languages set')
            elif slugify(val) not in worker_langs:
                failures.append(f'missing language: {val}')

    return (len(failures) == 0, failures)


# ============================================================
# SOFT SCORE COMPONENTS
# ============================================================

def _proximity_score(task: Task, worker: WorkerProfile) -> float:
    w_lat, w_lng = _worker_coords(worker)
    km = haversine_km(task.latitude, task.longitude, w_lat, w_lng)
    if km is not None:
        fence_km = max(0.05, task.geofence_radius_m / 1000.0)
        if km <= fence_km:
            return 1.0
        if km >= 100:
            return 0.0
        return max(0.0, 1.0 - (km - fence_km) / (100.0 - fence_km))
    task_county = (task.county or '').lower()
    worker_county = (getattr(worker, 'county', '') or '').lower()
    if task_county and worker_county and task_county == worker_county:
        return 0.75
    return 0.20


def _reward_effort_score(task: Task, *, max_rate: float) -> float:
    minutes = max(1, int(getattr(task, 'estimated_minutes', 15) or 15))
    try:
        rate = float(task.reward_kes) / minutes
    except (TypeError, ValueError):
        return 0.5
    if max_rate <= 0:
        return 0.5
    return min(1.0, rate / max_rate)


def _priority_score(task: Task) -> float:
    return {'LOW': 0.25, 'NORMAL': 0.50, 'HIGH': 0.75, 'URGENT': 1.00}\
        .get(task.priority, 0.50)


def _freshness_score(worker: WorkerProfile) -> float:
    last = getattr(worker, 'last_active_at', None) or getattr(worker, 'updated_at', None)
    if last is None:
        return 0.0
    now = timezone.now()
    if timezone.is_naive(last):
        last = timezone.make_aware(last, timezone.get_current_timezone())
    delta = now - last
    if delta <= timedelta(days=1):
        return 1.0
    if delta >= timedelta(days=30):
        return 0.0
    return max(0.0, 1.0 - delta.days / 30.0)


def _reliability_score(worker: WorkerProfile) -> float:
    """
    Prefer denormalized counters (`tasks_completed`, `tasks_rejected`).
    Fall back to live Task queries if those are zero.
    """
    completed = int(getattr(worker, 'tasks_completed', 0) or 0)
    rejected = int(getattr(worker, 'tasks_rejected', 0) or 0)
    total = completed + rejected

    if total == 0:
        stats = Task.objects.filter(assigned_to=worker).aggregate(
            total=Count('id'),
            completed=Count('id', filter=Q(status=TaskStatus.COMPLETED)),
            rejected=Count('id', filter=Q(status=TaskStatus.REJECTED)),
        )
        completed = stats['completed'] or 0
        rejected = stats['rejected'] or 0
        total = (stats['total'] or 0) + rejected

    if total == 0:
        return 0.5
    denom = max(1, completed + rejected)
    return max(0.0, min(1.0, completed / denom))


# ============================================================
# SCORING
# ============================================================

def score_worker(task: Task, worker: WorkerProfile, *,
                 max_rate: Optional[float] = None) -> Candidate:
    if max_rate is None:
        minutes = max(1, int(getattr(task, 'estimated_minutes', 15) or 15))
        try:
            max_rate = float(task.reward_kes) / minutes
        except (TypeError, ValueError):
            max_rate = 0.0

    reasons = {
        'proximity': _proximity_score(task, worker),
        'reward_effort': _reward_effort_score(task, max_rate=max_rate),
        'priority': _priority_score(task),
        'freshness': _freshness_score(worker),
        'reliability': _reliability_score(worker),
    }
    total = sum(reasons[k] * WEIGHTS[k] for k in WEIGHTS)
    return Candidate(worker=worker, score=round(total, 4), reasons=reasons)


# ============================================================
# CANDIDATE SEARCH
# ============================================================

def _base_worker_qs(worker_qs: Optional[Iterable]) -> Iterable:
    if worker_qs is not None:
        return worker_qs
    qs = WorkerProfile.objects.select_related('user')
    if hasattr(WorkerProfile, 'is_available'):
        qs = qs.filter(is_available=True)
    return qs


def candidates_for(task: Task, *, limit: int = 20,
                   worker_qs: Optional[Iterable] = None) -> List[Candidate]:
    qs = _base_worker_qs(worker_qs)

    minutes = max(1, int(getattr(task, 'estimated_minutes', 15) or 15))
    try:
        max_rate = float(task.reward_kes) / minutes
    except (TypeError, ValueError):
        max_rate = 0.0

    ranked: List[Candidate] = []
    for w in qs:
        ok, _ = meets_requirements(task, w)
        if not ok:
            continue
        ranked.append(score_worker(task, w, max_rate=max_rate))

    ranked.sort(key=lambda c: c.score, reverse=True)
    return ranked[:limit]


def best_worker(task: Task, *, worker_qs: Optional[Iterable] = None) \
        -> Optional[Candidate]:
    ranked = candidates_for(task, limit=1, worker_qs=worker_qs)
    return ranked[0] if ranked else None


# ============================================================
# EXPLAIN
# ============================================================

def explain(task: Task, worker: WorkerProfile) -> dict:
    ok, failures = meets_requirements(task, worker)
    if ok:
        cand = score_worker(task, worker)
        return {
            'task_id': str(task.id),
            'worker_id': str(worker.id),
            'eligible': True,
            'score': cand.score,
            'reasons': cand.reasons,
            'weights': WEIGHTS,
            'failures': [],
        }
    return {
        'task_id': str(task.id),
        'worker_id': str(worker.id),
        'eligible': False,
        'score': 0.0,
        'reasons': {},
        'weights': WEIGHTS,
        'failures': failures,
    }