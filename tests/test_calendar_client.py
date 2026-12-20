"""
Тесты клиента календаря без сети: подменённый транспорт httpx.

Проверяют то, что приёмочный комплект не видит:
* кэш — один и тот же день запрашивается один раз;
* 4xx/мусор/100 — отказ (CalendarRejected), а не запасное правило;
* 5xx/таймаут — запасное правило «будни» с признаком stale.
"""

import asyncio
from datetime import date

import httpx
import pytest

from app.services.calendar import CalendarClient, CalendarRejected

pytestmark = pytest.mark.asyncio


def _client(handler) -> CalendarClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return CalendarClient(
        http,
        base_url="http://calendar.test",
        retries=2,
        backoff_base=0.0,
    )


async def test_same_day_is_requested_once():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, text="0")

    client = _client(handler)

    assert await client.is_working_day(date(2026, 12, 21)) == (True, False)
    assert await client.is_working_day(date(2026, 12, 21)) == (True, False)

    assert len(calls) == 1


async def test_4xx_is_rejected_without_retry():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(404, text="not found")

    client = _client(handler)

    with pytest.raises(CalendarRejected):
        await client.is_working_day(date(2026, 12, 21))

    assert len(calls) == 1, "4xx не должен повторяться"


async def test_invalid_payload_is_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="100")

    client = _client(handler)

    with pytest.raises(CalendarRejected):
        await client.is_working_day(date(2026, 12, 21))


async def test_5xx_falls_back_to_weekday_rule():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(500, text="down")

    client = _client(handler)

    working, stale = await client.is_working_day(date(2026, 12, 21))  # понедельник
    assert (working, stale) == (True, True)
    assert len(calls) == 3, "5xx повторяется: первоначальная попытка + 2 ретрая"


async def test_same_day_is_requested_once_in_parallel():
    calls = []

    async def handler(request):
        calls.append(request.url.path)
        await asyncio.sleep(0.05)
        return httpx.Response(200, text="0")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = CalendarClient(http, "http://calendar.test")
        day = date(2026, 12, 21)
        results = await asyncio.gather(*(client.is_working_day(day) for _ in range(5)))
        assert results == [(True, False)] * 5
        assert len(calls) == 1
