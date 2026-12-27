"""The weather in a city now, from Open-Meteo: free for demos like this one, and without a key.

Only the city's position is sent. It is an extra, so any problem simply means "no weather".

Open-Meteo counts requests by internet address, and a free server shares its address with many
other apps. So it often refuses us. Then the visitor's browser asks, and sends us the answer.
"""

import logging
from time import monotonic as _clock
from typing import Annotated, Any, Literal

import httpx2
from pydantic import BaseModel, Field

from app.profile import CITY_CENTRES

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
WANTED = "temperature_2m,apparent_temperature,precipitation,weather_code"
ANSWER_WITHIN = 2.0  # seconds
GOOD_FOR = 1800.0  # seconds. After a problem too, so a broken service isn't asked all the time.

PLACES: dict[str, tuple[float, float]] = {city: at for city, at in CITY_CENTRES.items()}
HOT_FROM, COLD_UNTIL = 32, 18  # degrees, the way it feels outside


_get = httpx2.get  # by this name, so that the tests can stay offline


class Weather(BaseModel):
    degrees: int
    sky: Literal["clear", "cloudy", "foggy", "raining", "stormy"]
    feels: Literal["rain", "hot", "cold", "mild"]


class Readings(BaseModel):
    """What a visitor's browser got from Open-Meteo. Only that visitor's own ideas use it."""

    temperature_2m: Annotated[float | None, Field(ge=-60, le=60)] = None
    apparent_temperature: Annotated[float | None, Field(ge=-90, le=90)] = None
    precipitation: Annotated[float | None, Field(ge=0, le=1000)] = None
    weather_code: Annotated[int | None, Field(ge=0, le=99)] = None

    def weather(self) -> Weather | None:
        current = self.model_dump()
        return None if None in current.values() else _read(current)


_known: dict[str, tuple[float, Weather | None]] = {}  # kept in memory: when, and what


def weather_in(city: str) -> Weather | None:
    asked_at, found = _known.get(city, (None, None))
    if asked_at is None or _clock() - asked_at >= GOOD_FOR:
        _known[city] = (_clock(), found)  # others use the old one meanwhile, and don't ask too
        try:
            found = _read(_ask(city))
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as problem:
            log.warning("No weather for %s: %s", city, type(problem).__name__)
            found = None
        _known[city] = (_clock(), found)
    return found


def address_for(city: str) -> str:
    """Where a browser can ask for the weather itself."""
    return str(httpx2.URL(URL, params=_question(city)))


def _question(city: str) -> dict[str, str | float]:
    latitude, longitude = PLACES[city]
    return {"latitude": latitude, "longitude": longitude, "current": WANTED}


def _ask(city: str) -> dict[str, Any]:
    answer = _get(URL, params=_question(city), timeout=ANSWER_WITHIN)
    answer.raise_for_status()
    current: dict[str, Any] = answer.json()["current"]
    return current


def _read(current: dict[str, Any]) -> Weather:
    """The codes are the WMO's: 0 is a clear sky and 99 a storm with hail."""
    code, feels_like = int(current["weather_code"]), float(current["apparent_temperature"])
    sky: Literal["clear", "cloudy", "foggy", "raining", "stormy"]
    if code >= 95:
        sky = "stormy"
    elif code >= 51 or current["precipitation"] > 0:
        sky = "raining"
    elif code >= 45:
        sky = "foggy"
    else:
        sky = "cloudy" if code >= 2 else "clear"

    feels: Literal["rain", "hot", "cold", "mild"] = "mild"
    if sky in ("raining", "stormy"):
        feels = "rain"
    elif feels_like >= HOT_FROM:
        feels = "hot"
    elif feels_like <= COLD_UNTIL:
        feels = "cold"
    return Weather(degrees=round(current["temperature_2m"]), sky=sky, feels=feels)
