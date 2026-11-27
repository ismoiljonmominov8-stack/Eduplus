"""Oddiy xotiradagi cheklagich (sliding window).

Pilot uchun yetarli: bitta server jarayonida ishlaydi. Bir nechta worker yoki server bo'lsa,
har biri o'z hisobini yuritadi va server qayta ishga tushganda hisob nolga tushadi —
o'shanda Redis yoki PostgreSQL asosidagi cheklagichga o'tish kerak.

Eslatma: API va bot alohida jarayonda ishlasa, ularning hisoblari ham alohida.
"""
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: float):
        self.max_events = max_events
        self.window = window_seconds
        self._events: dict[object, deque[float]] = defaultdict(deque)

    def _trim(self, key: object, now: float) -> deque[float]:
        q = self._events[key]
        while q and now - q[0] >= self.window:
            q.popleft()
        return q

    def is_blocked(self, key: object, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        return len(self._trim(key, t)) >= self.max_events

    def record(self, key: object, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        self._trim(key, t).append(t)

    def reset(self) -> None:
        self._events.clear()


# Noto'g'ri sinf kodi: bitta akkaunt 10 daqiqada 10 marta xato qilsa, vaqtincha bloklanadi.
# Faqat xatolar sanaladi — to'g'ri kod bilan ishlayotgan odam cheklanmaydi.
join_code_failures = RateLimiter(max_events=10, window_seconds=600)
