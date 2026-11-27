"""Oddiy xotiradagi cheklagich (sliding window).

Pilot uchun yetarli: bitta server jarayonida ishlaydi. Bir nechta worker yoki server bo'lsa,
har biri o'z hisobini yuritadi va server qayta ishga tushganda hisob nolga tushadi —
o'shanda Redis yoki PostgreSQL asosidagi cheklagichga o'tish kerak.
"""
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: float):
        self.max_events = max_events
        self.window = window_seconds
        self._events: dict[object, deque[float]] = defaultdict(deque)

    def hit(self, key: object, now: float | None = None) -> bool:
        """Hodisani qayd etadi. Limitdan oshsa False qaytaradi (hodisa qayd etilmaydi)."""
        t = time.monotonic() if now is None else now
        q = self._events[key]
        while q and t - q[0] >= self.window:
            q.popleft()
        if len(q) >= self.max_events:
            return False
        q.append(t)
        return True

    def reset(self) -> None:
        self._events.clear()


# Sinf kodini tekshirish: bitta akkaunt 10 daqiqada 10 marta
join_lookup_limiter = RateLimiter(max_events=10, window_seconds=600)
