"""
Weather adapter with caching. Default provider = deterministic STUB so the app
runs offline. Set ADVISORY_WEATHER_PROVIDER=openweather + OPENWEATHER_API_KEY
in settings to switch to live calls.
"""
import hashlib
import random
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from .models import WeatherSnapshot, WeatherSource, WeatherAlert, SeverityLevel


CACHE_HOURS = getattr(settings, 'WEATHER_CACHE_HOURS', 3)


def _stub_weather(lat, lng, day):
    """Deterministic but realistic-looking stub keyed by lat/lng/date."""
    seed = f"{lat:.3f}:{lng:.3f}:{day.isoformat()}"
    rnd = random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16))
    base_temp = 22 + (lat - (-1.0)) * 2  # rough Kenya model
    tmax = round(base_temp + rnd.uniform(2, 8), 1)
    tmin = round(tmax - rnd.uniform(6, 12), 1)
    humidity = round(rnd.uniform(40, 92), 1)
    rain = 0.0 if rnd.random() < 0.55 else round(rnd.uniform(0.5, 25.0), 1)
    wind = round(rnd.uniform(2, 20), 1)
    conditions = ['Clear', 'Partly cloudy', 'Cloudy', 'Light rain', 'Heavy rain', 'Thunderstorm']
    cond = conditions[min(len(conditions) - 1, int(rain // 6) + (1 if humidity > 80 else 0))]
    return {
        'temp_c_min': tmin,
        'temp_c_max': tmax,
        'humidity_pct': humidity,
        'rainfall_mm': rain,
        'wind_kph': wind,
        'condition': cond,
    }


def _fetch_stub(lat, lng, day):
    return _stub_weather(lat, lng, day), {}


def _fetch_openweather(lat, lng, day):
    """
    Placeholder for real integration — returns stub if key missing.
    Replace body with `requests.get(f"https://api.openweathermap.org/...")`.
    """
    api_key = getattr(settings, 'OPENWEATHER_API_KEY', '')
    if not api_key:
        return _fetch_stub(lat, lng, day)
    return _fetch_stub(lat, lng, day)  # TODO: real HTTP call


PROVIDERS = {
    WeatherSource.STUB: _fetch_stub,
    WeatherSource.OPENWEATHER: _fetch_openweather,
}


def get_snapshot(lat, lng, day=None, county='', ward='', source=None, force=False):
    """
    Return a cached WeatherSnapshot for (lat, lng, day), fetching if stale/missing.
    """
    day = day or date.today()
    source = source or getattr(settings, 'ADVISORY_WEATHER_PROVIDER', WeatherSource.STUB)
    source = WeatherSource(source) if isinstance(source, str) else source

    if not force:
        existing = WeatherSnapshot.objects.filter(
            latitude=round(lat, 4), longitude=round(lng, 4),
            forecast_date=day, source=source,
        ).order_by('-fetched_at').first()
        if existing and (timezone.now() - existing.fetched_at) < timedelta(hours=CACHE_HOURS):
            return existing

    fetcher = PROVIDERS.get(source, _fetch_stub)
    data, raw = fetcher(lat, lng, day)

    snap, _ = WeatherSnapshot.objects.update_or_create(
        latitude=round(lat, 4), longitude=round(lng, 4),
        forecast_date=day, source=source,
        defaults={
            'county': county or '',
            'ward': ward or '',
            'fetched_at': timezone.now(),
            'raw_payload': raw,
            **data,
        },
    )
    _derive_alerts(snap)
    return snap


def _derive_alerts(snap):
    """Clear + regenerate alerts from a snapshot."""
    snap.alerts.all().delete()
    alerts = []

    if snap.rainfall_mm and snap.rainfall_mm >= 20:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='HEAVY_RAIN',
            severity=SeverityLevel.SEVERE if snap.rainfall_mm >= 40 else SeverityLevel.MODERATE,
            message=f"Forecast rainfall {snap.rainfall_mm} mm — delay spraying & fertilizer.",
        ))
    if snap.rainfall_mm is not None and snap.rainfall_mm == 0 and snap.temp_c_max and snap.temp_c_max > 32:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='DROUGHT', severity=SeverityLevel.MODERATE,
            message='Dry + hot conditions — monitor soil moisture.',
        ))
    if snap.temp_c_min is not None and snap.temp_c_min < 8:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='FROST', severity=SeverityLevel.SEVERE,
            message='Frost risk — protect seedlings overnight.',
        ))
    if snap.temp_c_max and snap.temp_c_max > 35:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='HEAT_STRESS', severity=SeverityLevel.MODERATE,
            message='Heat stress risk — irrigate early morning or evening.',
        ))
    if snap.wind_kph and snap.wind_kph > 25:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='WIND', severity=SeverityLevel.MODERATE,
            message='Strong winds — avoid spraying.',
        ))
    if snap.humidity_pct and snap.humidity_pct > 88:
        alerts.append(WeatherAlert(
            snapshot=snap, alert_type='HUMIDITY', severity=SeverityLevel.LOW,
            message='High humidity — fungal disease risk elevated.',
        ))

    if alerts:
        WeatherAlert.objects.bulk_create(alerts)
    return alerts


def forecast_window(lat, lng, county='', ward='', days=3):
    """Return snapshots for today..today+days."""
    out = []
    for i in range(days):
        out.append(get_snapshot(lat, lng, date.today() + timedelta(days=i),
                                county=county, ward=ward))
    return out