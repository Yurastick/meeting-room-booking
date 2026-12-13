
import asyncio
from datetime import date
from time import monotonic

import httpx


class CalendarClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 3.0,
        retries: int = 2,
        cache_ttl: int = 3600,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.cache_ttl = cache_ttl
        self.cache: dict[str, tuple[bool, float]] = {}

    async def is_working_day(self, day: date) -> tuple[bool, bool]:
        """
        Возвращает:
        (рабочий_день, данные_устарели)

        При отказе календаря использует резервную проверку
        по будням и отмечает данные как устаревшие.
        """
        key = day.strftime("%Y%m%d")
        now = monotonic()

        cached = self.cache.get(key)
        if cached and now - cached[1] < self.cache_ttl:
            return cached[0], False

        for attempt in range(self.retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=self.timeout
                ) as client:
                    response = await client.get(f"{self.base_url}/{key}")
                    response.raise_for_status()

                value = response.text.strip()

                if value == "0":
                    result = True
                elif value == "1":
                    result = False
                else:
                    raise ValueError("Календарь вернул некорректный ответ")

                self.cache[key] = (result, monotonic())
                return result, False

            except (httpx.HTTPError, ValueError):
                if attempt < self.retries:
                    await asyncio.sleep(0.2 * (attempt + 1))

        # Резервный режим: понедельник — пятница.
        fallback = day.weekday() < 5
        return fallback, True
