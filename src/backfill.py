"""Measure past frames once, to learn the weekly pattern. Safe to stop and rerun.

    python src/backfill.py [weeks]

Frames stay in memory; only numbers are written, to data/backfill/*.npz.
"""
from __future__ import annotations

import os
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import fetch
from forecast import SGT, SLOT, slot_of
from measure import CAMERAS, ROOT, Meter, quality

OUT = ROOT / "data" / "backfill"
SHARD = 48
AHEAD = 8


def download(slot: datetime) -> dict[str, tuple[datetime, np.ndarray]]:
    try:
        return fetch.grab(CAMERAS, slot)
    except Exception as e:
        print("list failed", slot, type(e).__name__, flush=True)
        return {}


def done_slots() -> set[int]:
    got = set()
    for p in OUT.glob("*.npz"):
        with np.load(p) as z:
            got |= set(z["slots"].tolist())
    return got


def save(rows: dict[str, np.ndarray], slots: list[int]) -> None:
    path = OUT / f"{slots[0]}_{len(slots)}.npz"
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        np.savez(f, slots=np.array(slots), **rows)
    os.replace(tmp, path)


def main() -> None:
    weeks = float(sys.argv[1]) if len(sys.argv) > 1 else 12
    OUT.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import ctypes

        # Keep Windows awake while this process runs; it ends with the process.
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    end = slot_of(datetime.now(SGT))
    slots = [end - i * SLOT for i in range(1, int(weeks * 7 * 48) + 1)]
    # Full hours first, so that a run cut short still covers every week.
    slots.sort(key=lambda t: (t.minute, -t.timestamp()))
    done = done_slots()
    todo = deque(t for t in slots if int(t.timestamp()) not in done)
    print(f"{len(todo)} of {len(slots)} slots to do", flush=True)
    meter, rows, names, t0, n = Meter(), {}, [], time.time(), 0
    with ThreadPoolExecutor(6) as pool:
        flying = deque()
        while todo or flying:
            while todo and len(flying) < AHEAD:
                t = todo.popleft()
                flying.append((int(t.timestamp()), pool.submit(download, t)))
            key, job = flying.popleft()
            for cam, (taken, im) in job.result().items():
                try:
                    feats = meter.features(im, cam)
                except ValueError as e:
                    print("skipped", key, cam, e, flush=True)
                    continue
                rows[f"{key}|{cam}|taken"], rows[f"{key}|{cam}|q"] = np.float64(taken.timestamp()), quality(im)
                rows.update({f"{key}|{k}": v.astype(np.float16) for k, v in feats.items()})
            names.append(key)
            n += 1
            if len(names) == SHARD or not (todo or flying):
                save(rows, names)
                rows, names = {}, []
                rate = (time.time() - t0) / n
                print(f"{datetime.now():%H:%M} {n} done, {rate:.2f} s each, {rate * (len(todo) + len(flying)) / 60:.0f} min left", flush=True)


if __name__ == "__main__":
    main()
