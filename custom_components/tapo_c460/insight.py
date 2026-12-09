"""Battery and solar insight: daily use, daily solar charge, days left.

Every battery reading (every 15 minutes by default) is kept for 14 days in
Home Assistant's storage. Drops between readings count as use, rises as
solar charge. Rates are averaged over up to the last 7 days, so they settle
after a day or two and follow the seasons.
"""

from __future__ import annotations

from dataclasses import dataclass
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN

KEEP_SECONDS = 14 * 86400
WINDOW_SECONDS = 7 * 86400
MIN_SPAN_SECONDS = 12 * 3600  # less data than this gives no estimate
MAX_GAP_SECONDS = 6 * 3600  # readings further apart than this aren't compared
SAVE_DELAY = 60


@dataclass
class BatteryStats:
    use_per_day: float | None  # % per day while not charging
    charge_per_day: float | None  # % per day gained from the panel
    net_per_day: float | None
    days_left: float | None  # at the current use, without any sun
    span_days: float  # how much history the numbers are based on


def compute(samples: list[tuple[float, int]], now: float, percent: int | None) -> BatteryStats:
    """samples: [(unix time, battery %)] oldest first."""
    window = [s for s in samples if s[0] >= now - WINDOW_SECONDS]
    used = gained = 0.0
    span = 0.0
    for (t1, p1), (t2, p2) in zip(window, window[1:], strict=False):
        gap = t2 - t1
        if gap <= 0 or gap > MAX_GAP_SECONDS:
            continue
        span += gap
        if p2 < p1:
            used += p1 - p2
        elif p2 > p1:
            gained += p2 - p1
    if span < MIN_SPAN_SECONDS:
        return BatteryStats(None, None, None, None, round(span / 86400, 2))
    days = span / 86400
    use = used / days
    charge = gained / days
    days_left = None
    if percent is not None and use > 0:
        days_left = round(percent / use, 1)
    return BatteryStats(round(use, 1), round(charge, 1), round(charge - use, 1), days_left,
                        round(days, 2))


class BatteryHistory:
    """Battery readings kept across restarts."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.battery_{entry_id}")
        self.samples: list[tuple[float, int]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.samples = [(float(t), int(p)) for t, p in data.get("samples", [])]

    def add(self, percent: int, charging: bool, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if self.samples and now - self.samples[-1][0] < 60:
            self.samples[-1] = (now, percent)
        else:
            self.samples.append((now, percent))
        cutoff = now - KEEP_SECONDS
        self.samples = [s for s in self.samples if s[0] >= cutoff]
        self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self) -> dict:
        return {"samples": self.samples}

    def stats(self, percent: int | None) -> BatteryStats:
        return compute(self.samples, time.time(), percent)

    async def async_remove(self) -> None:
        await self._store.async_remove()
