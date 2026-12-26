"""The weather is only an extra. Whatever happens to it, ordering must go on."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app import weather
from app.weather import weather_in


def says(**current: Any) -> httpx2.Response:
    """The answer Open-Meteo really sent on 26 December 2026, shortened."""
    usual = {
        "temperature_2m": 23.2,
        "apparent_temperature": 23.0,
        "precipitation": 0.0,
        "weather_code": 3,
    }
    body = {"latitude": 12.97, "longitude": 77.56, "current": usual | current}
    return httpx2.Response(200, json=body, request=httpx2.Request("GET", weather.URL))


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[dict[str, Any]]]:
    """Stands in for Open-Meteo: gives these answers in order and keeps what we asked."""

    def use(*answers: httpx2.Response | Exception) -> list[dict[str, Any]]:
        left, asked = iter(answers), []

        def get(url: str, params: dict[str, Any], timeout: float) -> httpx2.Response:
            asked.append(params)
            answer = next(left)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(weather, "_get", get)
        return asked

    return use


@pytest.mark.parametrize(
    ("current", "feels", "sky"),
    [
        ({}, "mild", "cloudy"),
        ({"weather_code": 0}, "mild", "clear"),
        ({"weather_code": 45}, "mild", "foggy"),
        ({"apparent_temperature": 32.0, "weather_code": 1}, "hot", "clear"),
        ({"apparent_temperature": 31.9}, "mild", "cloudy"),
        ({"apparent_temperature": 18.0}, "cold", "cloudy"),
        ({"weather_code": 61, "apparent_temperature": 35.0}, "rain", "raining"),
        ({"weather_code": 81}, "rain", "raining"),
        ({"weather_code": 95}, "rain", "stormy"),
        ({"precipitation": 0.4}, "rain", "raining"),
    ],
)
def test_the_weather_in_one_word(
    service: Any, current: dict[str, Any], feels: str, sky: str
) -> None:
    service(says(**current))
    found = weather_in("Bengaluru")
    assert found is not None
    assert (found.feels, found.sky, found.degrees) == (feels, sky, 23)


def test_only_the_citys_position_is_sent_and_only_twice_an_hour(
    service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1000.0
    monkeypatch.setattr(weather, "_clock", lambda: now)
    asked = service(says(), says(), says(temperature_2m=30.0))

    first = weather_in("Pune")
    assert weather_in("Pune") == first
    weather_in("Delhi")
    assert [(one["latitude"], one["longitude"]) for one in asked] == [
        (18.5204, 73.8567),
        (28.6139, 77.2090),
    ]
    assert set(asked[0]) == {"latitude", "longitude", "current"}

    now += weather.GOOD_FOR
    later = weather_in("Pune")
    assert later is not None
    assert later.degrees == 30


def test_many_visitors_at_once_ask_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def slow(*_: object, **__: object) -> httpx2.Response:
        asked.append(1)
        assert weather_in("Pune") is None, "the others don't wait for it"
        return says()

    monkeypatch.setattr(weather, "_get", slow)
    assert weather_in("Pune") is not None
    assert len(asked) == 1


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.ConnectTimeout("slow"),
        httpx2.Response(500, request=httpx2.Request("GET", weather.URL)),
        httpx2.Response(200, text="<html>", request=httpx2.Request("GET", weather.URL)),
        httpx2.Response(200, json={"error": True}, request=httpx2.Request("GET", weather.URL)),
        says(weather_code=None),
    ],
)
def test_a_broken_service_means_no_weather_and_is_left_alone_for_a_while(
    service: Any, answer: Any
) -> None:
    asked = service(answer)
    assert weather_in("Mumbai") is None
    assert weather_in("Mumbai") is None
    assert len(asked) == 1
