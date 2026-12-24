import json
import sys
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import fetch
import history
import measure
import update
from forecast import SGT, SLOT, slot_of

NOW = datetime(2026, 11, 24, 7, 10, tzinfo=SGT)  # a normal Tuesday
FULL = {"w_jb2sg": 3.0, "w_sg2jb": 0.5}


def past(n, row=FULL):
    return {slot_of(NOW) - i * SLOT: dict(row) for i in range(n)}


def test_history_file_round_trip_keeps_gaps_and_midnight():
    h = {datetime(2026, 11, 23, 23, 30, tzinfo=SGT): {"w_jb2sg": 1.25}, datetime(2026, 11, 24, 1, 0, tzinfo=SGT): {"w_sg2jb": 3.0}}
    assert history.parse(json.loads(json.dumps(history.dump(h, "m")))) == h


def test_trim_drops_old_slots():
    old = NOW - timedelta(weeks=13)
    assert list(history.trim({old: FULL, NOW: FULL}, NOW)) == [NOW]


def test_missing_camera_gives_no_level():
    assert measure.routes({"w_sg2jb_road": 3.0, "w_sg2jb_ramp": 0.0})["w_sg2jb"] is None
    assert measure.routes({})["w_jb2sg"] is None


def test_queue_back_on_the_expressway_is_full():
    s = {"w_sg2jb_road": 3.0, "w_sg2jb_ramp": 0.0, "w_sg2jb_bke": 0.0}
    assert measure.routes(s)["w_sg2jb"] == 2
    assert measure.routes(s | {"w_sg2jb_bke": 2.0})["w_sg2jb"] == 3


def test_a_queue_on_the_bridge_counts_when_the_approach_is_free():
    # Seen on 25 Dec 2026, 01:21: the bridge scored 2.46 and was reported as free.
    s = {"w_sg2jb_road": 0.0, "w_sg2jb_ramp": 0.15, "w_sg2jb_bke": 0.0, "w_sg2jb_bridge": 2.46}
    assert measure.routes(s)["w_sg2jb"] == 2.46


def test_blank_or_foggy_frame_is_not_an_empty_road():
    assert not measure.readable(measure.quality(np.full((1080, 1920, 3), 120, np.uint8)))
    noisy = np.random.default_rng(0).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
    assert measure.readable(measure.quality(noisy))


def test_live_file_with_fresh_data():
    live = update.build(past(48 * 14), {"w_jb2sg": 2.9}, NOW, NOW)
    r = live["routes"]["w_jb2sg"]
    assert r["now"] == 3 and len(r["next"]) == 48 and r["week"] == "3" * 336
    assert live["from"] == "2026-11-24T07:30:00+08:00"
    assert live["routes"]["w_sg2jb"]["now"] is None
    assert live["busy"] == []


def test_live_file_without_frames_or_history():
    live = update.build({}, {}, None, NOW)
    assert live["taken"] is None and live["routes"]["w_jb2sg"] == {"now": None, "next": "." * 48, "week": "." * 336}


def test_holidays_are_announced():
    assert "2026-12-25" in update.build({}, {}, None, datetime(2026, 12, 20, 9, tzinfo=SGT))["busy"]


def http(code):
    def get(url, **_):
        raise urllib.error.HTTPError(url, code, "x", {}, None)
    return get


@pytest.fixture
def seed(tmp_path, monkeypatch):
    p = tmp_path / "seed.json"
    p.write_text(json.dumps(history.dump(past(4), "m1")))
    monkeypatch.setattr(update, "SEED", p)
    return json.loads(p.read_text())


def test_first_run_uses_the_seed_but_an_outage_stops_the_run(seed, monkeypatch):
    monkeypatch.setattr(fetch, "_get", http(404))
    assert update.load_state("https://x.example") == seed
    monkeypatch.setattr(fetch, "_get", http(503))
    with pytest.raises(urllib.error.HTTPError):
        update.load_state("https://x.example")


def test_history_from_another_model_is_dropped(seed, monkeypatch):
    monkeypatch.setattr(fetch, "_get", lambda url: json.dumps(seed | {"model": "old"}).encode())
    assert update.load_state("https://x.example")["model"] == "m1"


def test_catch_up_fills_gaps_and_stops_at_a_failure(monkeypatch):
    asked, h = [], {}

    def grab(cams, when):
        asked.append(when)
        if len(asked) == 3:
            raise urllib.error.URLError("down")
        return {}

    monkeypatch.setattr(fetch, "grab", grab)
    monkeypatch.setattr(update, "measure", lambda m, f: FULL)
    start = slot_of(NOW) - 5 * SLOT
    until = update.catch_up(None, h, start, NOW)
    assert until == start + 2 * SLOT and len(h) == 2  # the third is asked again next run
    asked.append(None)
    assert update.catch_up(None, h, until, NOW) == slot_of(NOW) and len(h) == 5


def test_catch_up_does_not_run_forever(monkeypatch):
    monkeypatch.setattr(fetch, "grab", lambda cams, when: {})
    start = slot_of(NOW) - 500 * SLOT
    assert update.catch_up(None, {}, start, NOW) == start + update.MAX_FILL * SLOT


def test_old_or_broken_frames_are_left_out(monkeypatch):
    good = "https://images.data.gov.sg/a.jpg"
    monkeypatch.setattr(fetch, "list_frames", lambda when=None: {"a": (NOW, good), "b": (NOW - timedelta(hours=1), good), "c": (NOW, "bad")})

    def load(url):
        if url == "bad":
            raise OSError("truncated")
        return np.zeros((4, 4, 3), np.uint8)

    monkeypatch.setattr(fetch, "load_image", load)
    assert list(fetch.grab(("a", "b", "c", "d"), NOW)) == ["a"]
