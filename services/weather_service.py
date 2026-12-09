from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from bot.logger import logger
from config import settings

WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


@dataclass
class WeatherReport:
    city_label: str
    latitude: float
    longitude: float
    timezone: str
    current: dict[str, Any]
    hourly_24h: list[dict[str, Any]]
    daily_7d: list[dict[str, Any]]


class WeatherService:
    """Open-Meteo weather & geocoding client with in-memory TTL caching."""

    GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, cache_ttl_seconds: int = 600) -> None:
        self._cache: dict[str, tuple[float, WeatherReport]] = {}
        self.cache_ttl = cache_ttl_seconds

    @staticmethod
    def describe_code(code: int | None) -> str:
        if code is None:
            return "Unknown"
        return WMO_CODES.get(int(code), f"Condition ({code})")

    async def search_city(self, query: str, count: int = 5) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            resp = await client.get(
                self.GEOCODE_URL,
                params={"name": query.strip(), "count": count, "language": "en", "format": "json"},
            )
            resp.raise_for_status()
            data = resp.json()
            return list(data.get("results") or [])

    async def get_weather_by_city(self, city_query: str) -> tuple[WeatherReport | None, str]:
        cache_key = city_query.strip().lower()
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and (now - cached[0]) < self.cache_ttl:
            return cached[1], ""

        try:
            locations = await self.search_city(city_query, count=1)
            if not locations:
                return None, f"Could not find location matching '{city_query}'."
            loc = locations[0]
            lat = float(loc["latitude"])
            lon = float(loc["longitude"])
            label_parts = [loc.get("name"), loc.get("admin1"), loc.get("country")]
            city_label = ", ".join(p for p in label_parts if p)

            async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
                resp = await client.get(
                    self.FORECAST_URL,
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "timezone": "auto",
                        "current": ",".join(
                            [
                                "temperature_2m",
                                "relative_humidity_2m",
                                "apparent_temperature",
                                "precipitation_probability",
                                "weather_code",
                                "wind_speed_10m",
                            ]
                        ),
                        "hourly": "temperature_2m,precipitation_probability,weather_code,wind_speed_10m",
                        "daily": ",".join(
                            [
                                "weather_code",
                                "temperature_2m_max",
                                "temperature_2m_min",
                                "sunrise",
                                "sunset",
                                "precipitation_probability_max",
                                "wind_speed_10m_max",
                            ]
                        ),
                        "forecast_days": 7,
                    },
                )
                resp.raise_for_status()
                raw = resp.json()

            current_raw = raw.get("current") or {}
            hourly_raw = raw.get("hourly") or {}
            daily_raw = raw.get("daily") or {}

            hourly_24h: list[dict[str, Any]] = []
            h_times = hourly_raw.get("time") or []
            for idx in range(min(24, len(h_times))):
                hourly_24h.append(
                    {
                        "time": h_times[idx],
                        "temp": (hourly_raw.get("temperature_2m") or [None] * 24)[idx],
                        "rain_prob": (hourly_raw.get("precipitation_probability") or [0] * 24)[idx],
                        "code": (hourly_raw.get("weather_code") or [0] * 24)[idx],
                        "wind": (hourly_raw.get("wind_speed_10m") or [0] * 24)[idx],
                    }
                )

            daily_7d: list[dict[str, Any]] = []
            d_times = daily_raw.get("time") or []
            for idx in range(min(7, len(d_times))):
                daily_7d.append(
                    {
                        "date": d_times[idx],
                        "code": (daily_raw.get("weather_code") or [0] * 7)[idx],
                        "t_max": (daily_raw.get("temperature_2m_max") or [None] * 7)[idx],
                        "t_min": (daily_raw.get("temperature_2m_min") or [None] * 7)[idx],
                        "sunrise": (daily_raw.get("sunrise") or [""] * 7)[idx],
                        "sunset": (daily_raw.get("sunset") or [""] * 7)[idx],
                        "rain_prob": (daily_raw.get("precipitation_probability_max") or [0] * 7)[idx],
                        "wind_max": (daily_raw.get("wind_speed_10m_max") or [0] * 7)[idx],
                    }
                )

            today = daily_7d[0] if daily_7d else {}
            report = WeatherReport(
                city_label=city_label,
                latitude=lat,
                longitude=lon,
                timezone=str(raw.get("timezone") or "UTC"),
                current={
                    "temp": current_raw.get("temperature_2m"),
                    "feels_like": current_raw.get("apparent_temperature"),
                    "humidity": current_raw.get("relative_humidity_2m"),
                    "wind_speed": current_raw.get("wind_speed_10m"),
                    "rain_prob": current_raw.get("precipitation_probability")
                    if current_raw.get("precipitation_probability") is not None
                    else today.get("rain_prob", 0),
                    "code": current_raw.get("weather_code"),
                    "condition": self.describe_code(current_raw.get("weather_code")),
                    "sunrise": today.get("sunrise", ""),
                    "sunset": today.get("sunset", ""),
                },
                hourly_24h=hourly_24h,
                daily_7d=daily_7d,
            )
            self._cache[cache_key] = (now, report)
            return report, ""
        except httpx.HTTPError as exc:
            logger.warning("Weather API error for %s: %s", city_query, exc)
            return None, "Weather service is temporarily unavailable. Please try again soon."
        except Exception as exc:
            logger.error("Unexpected weather error: %s", exc)
            return None, f"Failed to fetch weather: {exc}"


weather_service = WeatherService()
