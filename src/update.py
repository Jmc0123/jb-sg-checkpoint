"""One scheduled run: measure now, fill slots missed since the last run, publish.

    python src/update.py <output folder> [address of the published site]

The published history.json is the only memory between runs, so no data is
committed. Without a site (first run), the history starts from config/seed.json.
"""
from __future__ import annotations

import json
import sys
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import fetch
from forecast import SGT, SHOWN, SLOT, TAU, Pattern, is_special, level, predict, slot_of
from history import SEED, dump, model_id, parse, trim
from measure import CAMERAS, Meter, quality, readable, routes

CAMS = tuple(c for c, cfg in CAMERAS.items() if any(k.startswith("w_") for k in cfg["rois"]))
MAX_FILL = 40  # slots per run, about five minutes on a GitHub runner
LICENCE = "https://data.gov.sg/open-data-licence"


def load_state(site: str | None) -> dict:
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    if not site:
        return seed
    try:
        state = json.loads(fetch._get(site.rstrip("/") + "/history.json"))
    except urllib.error.HTTPError as e:
        # Only "never published" may start over. Any other failure stops the run,
        # and the site keeps its last good version.
        if e.code != 404:
            raise
        return seed
    return state if state.get("model") == seed["model"] else seed


def measure(meter: Meter, frames: dict) -> dict[str, float]:
    lanes = {}
    for cam, (_, im) in frames.items():
        try:
            if readable(quality(im)):
                lanes |= meter.scores(meter.features(im, cam))
        except ValueError as e:
            print("skipped", cam, e)
    return {r: s for r, s in routes(lanes).items() if r in SHOWN and s is not None}


def catch_up(meter: Meter, history: dict, until: datetime, now: datetime) -> datetime:
    """Measure the slots after `until`, oldest first. Returns the last slot dealt with."""
    for _ in range(MAX_FILL):
        slot = until + SLOT
        if slot > now:
            break
        try:
            row = measure(meter, fetch.grab(CAMS, slot))
        except (OSError, ValueError) as e:
            print("list failed, will retry next run:", slot, type(e).__name__)
            break
        if row:
            history[slot] = row
        until = slot
    return until


def build(history: dict, current: dict[str, float], taken: datetime | None, now: datetime) -> dict:
    pattern, here = Pattern(history, now), slot_of(now)
    monday = (here - timedelta(days=here.weekday())).replace(hour=0, minute=0)

    def digits(scores) -> str:
        return "".join("." if s is None else str(level(s)) for s in scores)

    out = {}
    for r in SHOWN:
        c = current.get(r)
        out[r] = {
            "now": None if c is None else level(c),
            "next": digits(predict(pattern, r, now, c, here + i * SLOT, TAU) for i in range(1, 49)),
            "week": digits(pattern.at(r, monday + i * SLOT) for i in range(336)),
        }
    return {
        "v": 1,
        "updated": now.isoformat(timespec="seconds"),
        "taken": taken and taken.isoformat(timespec="seconds"),
        "from": (here + SLOT).isoformat(),  # first slot of "next"; "week" starts on Monday 00:00
        "busy": [d.isoformat() for i in range(14) if is_special(d := (now + timedelta(days=i)).date())],
        "routes": out,
        "source": "Contains information from Traffic Images (LTA) accessed from data.gov.sg, under the Open Data Licence v1.0",
        "licence": LICENCE,
    }


def main() -> None:
    folder, site = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
    now = datetime.now(SGT)
    state = load_state(site)
    # The seed also fills holes, so that a longer backfill can be added later.
    history = parse(json.loads(SEED.read_text(encoding="utf-8"))) | parse(state)
    until = datetime.fromisoformat(state["until"]).astimezone(SGT) if "until" in state else max(history)
    meter = Meter(cameras=CAMS)
    until = catch_up(meter, history, until, now)
    history = trim(history, now)
    try:
        frames = fetch.grab(CAMS, None, timedelta(minutes=20))
    except (OSError, ValueError) as e:
        print("no live frames:", type(e).__name__)
        frames = {}
    current = measure(meter, frames)
    now = datetime.now(SGT)
    live = build(history, current, min((t for t, _ in frames.values()), default=None), now)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "live.json").write_text(json.dumps(live), encoding="utf-8")
    (folder / "history.json").write_text(json.dumps(dump(history, model_id()) | {"until": until.isoformat()}), encoding="utf-8")
    print({r: v["now"] for r, v in live["routes"].items()}, "history until", until, len(history), "slots")


if __name__ == "__main__":
    main()
