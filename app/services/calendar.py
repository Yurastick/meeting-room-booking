"""
Клиент производственного календаря (isdayoff.ru и его заглушка).

Правила:

* ``httpx.AsyncClient`` — один на приложение, приходит снаружи;
* один экземпляр ``CalendarClient`` на приложение (создаётся в lifespan),
  поэтому кэш дней общий для всех запросов;
* таймаут раздельный: на соединение и на чтение ответа;
* повтор — только для таймаута, обрыва соединения и 5xx; на 4xx повторов нет;
* 4xx, код ``100`` и мусор в теле — это отказ календаря (``CalendarRejected``),
  а не «недоступность»: бронь по такому ответу не создаётся;
* недоступность календаря (таймаут, обрыв, 5xx) не роняет сервис: запасное
  правило «рабочие дни — понедельник-пятница», а вызывающая сторона получает
  признак ``stale`` и отдаёт его в поле ``calendar_data_stale``.
"""

from __future__ import annotations

import asyncio
import random
from datetime import date
from time import monotonic

import httpx


class CalendarUnavailable(Exception):
    """Временная проблема: имеет смысл повторить запрос."""


class CalendarRejected(Exception):
    """Календарь ответил, но ответ невалиден: повторять и подменять нельзя."""


class CalendarClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        base_url: str,
        connect_timeout: float = 2.0,
        read_timeout: float = 2.0,
        retries: int = 2,
        backoff_base: float = 0.2,
        cache_ttl: float = 300.0,
    ) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        self._retries = retries
        self._backoff_base = backoff_base
        self._cache_ttl = cache_ttl
        self._cache: dict[date, tuple[bool, float]] = {}

    async def is_working_day(self, day: date) -> tuple[bool, bool]:
        """
        Возвращает пару ``(рабочий_день, данные_устарели)``.

        ``stale=True`` — календарь был недоступен, день определён запасным
        правилом. Если календарь ответил отказом (4xx, 100, мусор), бросается
        ``CalendarRejected`` — бронь по такому ответу не создаётся.
        """
        if self._cache_ttl > 0:
            cached = self._cache.get(day)
            if cached is not None and monotonic() - cached[1] < self._cache_ttl:
                return cached[0], False

        answer = await self._ask(day)

        if answer is None:
            return day.weekday() < 5, True

        if self._cache_ttl > 0:
            self._cache[day] = (answer, monotonic())
        return answer, False

    async def _ask(self, day: date) -> bool | None:
        url = f"{self._base_url}/{day.strftime('%Y%m%d')}"

        for attempt in range(self._retries + 1):
            try:
                return await self._request(url)
            except CalendarUnavailable:
                if attempt == self._retries:
                    return None
                await asyncio.sleep(self._backoff(attempt))

        return None

    async def _request(self, url: str) -> bool | None:
        try:
            response = await self._http.get(url, timeout=self._timeout)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise CalendarUnavailable(str(exc)) from exc

        if response.status_code >= 500:
            raise CalendarUnavailable(f"upstream {response.status_code}")

        if response.status_code >= 400:
            raise CalendarRejected(f"upstream {response.status_code}")

        value = response.text.strip()

        if value == "0":
            return True
        if value == "1":
            return False

        # "100" — некорректная дата, остальное — мусор. Повтор не поможет,
        # и подменять такой ответ будничным правилом нельзя.
        raise CalendarRejected(f"unexpected payload: {value!r}")

    def _backoff(self, attempt: int) -> float:
        """Экспоненциальная пауза со случайной добавкой."""
        base = self._backoff_base * (2**attempt)
        return base + random.uniform(0, self._backoff_base)
