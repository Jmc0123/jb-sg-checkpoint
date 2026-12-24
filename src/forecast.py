"""Weekly pattern per direction, corrected by what the cameras see now.

Scores run from 0 (free) to 3 (full). Time is cut into 30-minute slots, SGT.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
SGT = timezone(timedelta(hours=8))
SLOT = timedelta(minutes=30)
ROUTES = ("w_jb2sg", "t_jb2sg", "w_sg2jb", "t_sg2jb")
# Tuas scored 83% on held-out photos, under the 85% bar, so it is not published yet.
SHOWN = ("w_jb2sg", "w_sg2jb")
TAU = 1.0  # hours; chosen by backtest.py
_H = json.loads((ROOT / "config" / "holidays.json").read_text(encoding="utf-8"))
HOLIDAYS = {date.fromisoformat(d) for d in _H["public"]}
BUSY = [(date.fromisoformat(p["from"]), date.fromisoformat(p["to"])) for p in _H["busy_periods"]]


def slot_of(t: datetime) -> datetime:
    t = t.astimezone(SGT)
    return t.replace(minute=t.minute // 30 * 30, second=0, microsecond=0)


def is_special(d: date) -> bool:
    """A public holiday, the day before one, or an announced busy period."""
    return d in HOLIDAYS or d + timedelta(days=1) in HOLIDAYS or any(a <= d <= b for a, b in BUSY)


class Pattern:
    """Median score for each (weekday, slot), from normal days only."""

    def __init__(self, history: dict[datetime, dict[str, float]], now: datetime, weeks: int = 12):
        cells = defaultdict(list)
        for t, row in history.items():
            if now - timedelta(weeks=weeks) <= t < now and not is_special(t.date()):
                for route, score in row.items():
                    if score is not None:
                        cells[route, t.weekday(), t.hour * 2 + t.minute // 30].append(score)
        self.cells = cells

    def at(self, route: str, t: datetime) -> float | None:
        # Neighbouring slots steady the median: one weekday slot has few samples.
        got = []
        for d in (-1, 0, 0, 1):
            n = t + d * SLOT
            got += self.cells.get((route, n.weekday(), n.hour * 2 + n.minute // 30), [])
        return median(got) if got else None


def predict(pattern: Pattern, route: str, now: datetime, current: float | None, t: datetime, tau_h: float) -> float | None:
    """The usual score at `t`, shifted by today's deviation, which fades with time."""
    usual = pattern.at(route, t)
    here = pattern.at(route, slot_of(now))
    if usual is None or current is None or here is None or tau_h <= 0:
        return usual
    fade = math.exp(-max(0.0, (t - now).total_seconds() / 3600) / tau_h)
    return min(3.0, max(0.0, usual + (current - here) * fade))


def level(score: float) -> int:
    return min(3, max(0, int(score + 0.5)))


def best_window(points: list[tuple[datetime, float]]) -> tuple[datetime, datetime] | None:
    """The calmest run of slots: lowest level, and the earliest one on a tie."""
    if not points:
        return None
    low = min(level(s) for _, s in points)
    start = next(i for i, (_, s) in enumerate(points) if level(s) == low)
    end = start
    while end + 1 < len(points) and level(points[end + 1][1]) == low:
        end += 1
    return points[start][0], points[end][0] + SLOT
