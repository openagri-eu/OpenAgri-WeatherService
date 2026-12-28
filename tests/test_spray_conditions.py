from unittest.mock import patch

import httpx
import pytest

from src.utils import SprayStatus, evaluate_spray_conditions

RealAsyncClient = httpx.AsyncClient

# Good values for everything except the temperature, so the temperature decides the verdict.
GOOD = dict(wind=5, precipitation=0, humidity=70, delta_t=4)


@pytest.mark.parametrize(
    "temp, expected",
    [
        (-3, SprayStatus.UNSUITABLE),   # frost
        (3.9, SprayStatus.UNSUITABLE),
        (4, SprayStatus.MARGINAL),
        (7.9, SprayStatus.MARGINAL),
        (8, SprayStatus.OPTIMAL),
        (17.9, SprayStatus.OPTIMAL),
        (18, SprayStatus.MARGINAL),
        (25, SprayStatus.MARGINAL),
        (25.1, SprayStatus.UNSUITABLE),
    ],
)
def test_temperature_limits(temp, expected):
    condition, status = evaluate_spray_conditions(temp=temp, **GOOD)
    assert status["temperature_status"] == expected
    assert condition == expected


def test_verdict_is_the_worst_check():
    condition, status = evaluate_spray_conditions(temp=12, wind=20, precipitation=0, humidity=70, delta_t=4)
    assert status["temperature_status"] == SprayStatus.OPTIMAL
    assert status["wind_status"] == SprayStatus.MARGINAL
    assert condition == SprayStatus.MARGINAL

    condition, _ = evaluate_spray_conditions(temp=2, wind=20, precipitation=0, humidity=70, delta_t=4)
    assert condition == SprayStatus.UNSUITABLE


@pytest.mark.anyio
@pytest.mark.parametrize(
    "wind, expected",
    [
        (10, "optimal"),
        (14.9, "optimal"),
        (15, "marginal"),
        (25, "marginal"),
        (25.1, "unsuitable"),
    ],
)
async def test_hourly_forecast_rates_the_wind_open_meteo_sends(async_client, wind, expected):
    """Open-Meteo sends the wind in km/h unless the request asks for another unit, so it is rated as it comes."""
    def open_meteo(request):
        assert "wind_speed_unit" not in request.url.params
        # Good values for everything except the wind, so the wind decides the verdict.
        return httpx.Response(200, json={"hourly": {
            "time": ["2026-12-28T09:00"],
            "temperature_2m": [12],
            "relative_humidity_2m": [70],
            "precipitation": [0],
            "wind_speed_10m": [wind],
        }})

    with patch(
        "src.external_services.openmeteo.httpx.AsyncClient",
        lambda *args, **kwargs: RealAsyncClient(transport=httpx.MockTransport(open_meteo)),
    ):
        response = await async_client.get("/api/v1/forecast/hourly/spray/", params={"lat": 38.25, "lon": 21.74})

    assert response.status_code == 200
    [hour] = response.json()
    assert hour["detailed_status"]["wind_status"] == expected
    assert hour["spray_conditions"] == expected
