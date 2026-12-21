"""Weather from Open-Meteo's free JSON API (geocoding + forecast). No scraping,
no API key. Only a city name is sent."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

import config
from lookup.types import Intent, LookupFailed

_GEO = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"
_TIMEOUT = 8

_WMO = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy", 51: "drizzling", 53: "drizzling", 55: "drizzling",
    56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain",
    63: "raining", 65: "raining heavily", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snowing", 75: "snowing heavily", 77: "snowing",
    80: "showery", 81: "showery", 82: "heavy showers", 85: "snow showers",
    86: "snow showers", 95: "thunderstorms", 96: "thunderstorms",
    99: "thunderstorms",
}


def _get(url: str, params: dict) -> dict:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full, headers={"User-Agent": "Bati"})
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return json.load(resp)
    except Exception as exc:  # noqa: BLE001 - network, DNS, JSON...
        raise LookupFailed("I couldn't reach the weather service.") from exc


def _temp(celsius: float) -> int:
    if config.TEMP_UNIT == "fahrenheit":
        return round(celsius * 9 / 5 + 32)
    return round(celsius)


def _unit_word() -> str:
    return "degrees" if config.TEMP_UNIT == "celsius" else "degrees Fahrenheit"


def answer(intent: Intent) -> str:
    city = intent.query or config.DEFAULT_CITY
    if not city:
        raise LookupFailed("Which city? Try asking, what's the weather in Paris.")
    geo = _get(_GEO, {"name": city, "count": 1, "language": "en", "format": "json"})
    places = geo.get("results") or []
    if not places:
        raise LookupFailed(f"I couldn't find a place called {city}.")
    place = places[0]
    data = _get(_FORECAST, {
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max",
        "timezone": "auto", "forecast_days": 2,
    })
    name = place["name"]
    daily, unit = data["daily"], _unit_word()
    i = 1 if intent.tomorrow else 0
    high, low = _temp(daily["temperature_2m_max"][i]), _temp(daily["temperature_2m_min"][i])
    rain = daily["precipitation_probability_max"][i]
    sky = _WMO.get(daily["weather_code"][i], "mixed")
    if intent.tomorrow:
        text = f"Tomorrow in {name}: {sky}, a high of {high} and a low of {low} {unit}"
    else:
        cur = data["current"]
        now = _temp(cur["temperature_2m"])
        feels = _temp(cur["apparent_temperature"])
        sky_now = _WMO.get(cur["weather_code"], sky)
        text = (f"In {name} it's {now} {unit} and {sky_now}, feeling like {feels}, "
                f"with a high of {high} and a low of {low}")
    if rain is not None and rain >= 30:
        text += f", and a {rain} percent chance of rain"
    return text + "."
