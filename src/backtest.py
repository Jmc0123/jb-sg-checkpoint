"""How good is the forecast? Tune the fade time on older weeks, test on the last two.

    python src/backtest.py
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from forecast import SHOWN, SLOT, Pattern, is_special, level, predict
from history import from_backfill

TAUS = (0, 0.5, 1, 1.5, 2, 3, 4, 6, 9)
AHEAD = (1, 2, 4, 6, 8, 12, 16, 24)  # slots: 30 minutes to 12 hours


def errors(history: dict, days: list, taus: tuple) -> dict:
    """{(route, ahead, tau): [(real, forecast)]}, using only data from before each day."""
    out = {}
    for day in days:
        pattern = Pattern(history, day)
        for i in range(48):
            now = day + i * SLOT
            for r in SHOWN:
                current = history.get(now, {}).get(r)
                if current is None:
                    continue
                for a in AHEAD:
                    t = now + a * SLOT
                    real = history.get(t, {}).get(r)
                    if real is None or is_special(t.date()):
                        continue
                    for tau in taus:
                        got = predict(pattern, r, now, current, t, tau)
                        if got is not None:
                            out.setdefault((r, a, tau), []).append((real, got))
    return out


def mae(e: dict, **want) -> float:
    rows = [np.abs(np.subtract(*np.array(v).T)) for (r, a, tau), v in e.items()
            if all({"r": r, "a": a, "tau": tau}[k] == x for k, x in want.items())]
    return float(np.concatenate(rows).mean())


def main() -> None:
    history = from_backfill()
    last = max(history).replace(hour=0, minute=0)
    days = [last - timedelta(days=i) for i in range(1, 36)]
    test, tune = days[:14], days[14:]
    e = errors(history, tune, TAUS)
    for tau in TAUS:
        print(f"tune  tau {tau:>3} h  mean error {mae(e, tau=tau):.3f}")
    best = min(TAUS, key=lambda t: mae(e, tau=t))
    e = errors(history, test, (0, best))
    print(f"\ntest {test[-1]:%d %b} to {test[0]:%d %b}, tau {best} h against the plain median")
    for r in SHOWN:
        for a in AHEAD:
            if (r, a, 0) not in e:
                continue  # the history has no half hours yet
            pairs = {t: np.array(e[r, a, t]) for t in (0, best)}
            cells = []
            for t, p in pairs.items():
                d = np.array([level(x) - level(y) for x, y in p])
                cells.append(f"error {np.abs(p[:, 0] - p[:, 1]).mean():.2f}, exact {np.mean(d == 0):.0%}, within one {np.mean(abs(d) <= 1):.0%}")
            print(f"  {r} +{a / 2:>4} h  median: {cells[0]} | corrected: {cells[1]}")
    m0, m1 = mae(e, tau=0), mae(e, tau=best)
    print(f"all: median {m0:.3f}, corrected {m1:.3f} -> use {'tau ' + str(best) if m1 < m0 else 'the plain median (tau 0)'}")


if __name__ == "__main__":
    main()
