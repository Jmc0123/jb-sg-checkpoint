import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from forecast import SGT, SLOT, Pattern, best_window, is_special, level, predict, slot_of

NOW = datetime(2026, 11, 24, 7, 10, tzinfo=SGT)  # a normal Tuesday


def history(score=lambda t: 3.0 if t.hour == 7 else 0.0):
    t, out = slot_of(NOW) - timedelta(weeks=4), {}
    while t < slot_of(NOW):
        out[t] = {"w_jb2sg": score(t)}
        t += SLOT
    return out


def test_pattern_learns_the_rush_hour():
    p = Pattern(history(), NOW)
    assert p.at("w_jb2sg", datetime(2026, 11, 25, 7, 0, tzinfo=SGT)) == 3
    assert p.at("w_jb2sg", datetime(2026, 11, 25, 13, 0, tzinfo=SGT)) == 0


def test_midnight_neighbours_use_the_right_weekday():
    # Only Saturdays are busy: Sunday 00:00 may look back at Saturday 23:30, not at next Saturday.
    p = Pattern(history(lambda t: 3.0 if t.weekday() == 5 else 0.0), NOW)
    assert p.at("w_jb2sg", datetime(2026, 11, 28, 23, 30, tzinfo=SGT)) == 3
    assert p.at("w_jb2sg", datetime(2026, 11, 29, 0, 0, tzinfo=SGT)) == 0


def test_holidays_do_not_shape_normal_days():
    assert is_special(datetime(2026, 11, 9).date()) and is_special(datetime(2026, 12, 24).date())
    h = history(lambda t: 3.0 if is_special(t.date()) else 0.0)
    assert Pattern(h, NOW).at("w_jb2sg", datetime(2026, 11, 30, 12, 0, tzinfo=SGT)) == 0


def test_deviation_fades_and_stays_in_range():
    p = Pattern(history(lambda t: 1.0), NOW)
    near = predict(p, "w_jb2sg", NOW, 3.0, NOW + SLOT, 2)
    far = predict(p, "w_jb2sg", NOW, 3.0, NOW + timedelta(hours=10), 2)
    assert 1 < far < 1.1 < 2 < near <= 3


def test_missing_data_gives_the_usual_or_nothing():
    p = Pattern(history(), NOW)
    assert predict(p, "w_jb2sg", NOW, None, datetime(2026, 11, 25, 7, 0, tzinfo=SGT), 2) == 3
    assert predict(p, "t_jb2sg", NOW, 2.0, NOW, 2) is None


def test_best_window_crosses_midnight():
    t0 = datetime(2026, 11, 24, 22, 30, tzinfo=SGT)
    pts = [(t0 + i * SLOT, s) for i, s in enumerate([2, 1, 0.2, 0.3, 0.1, 2])]
    assert best_window(pts) == (t0 + 2 * SLOT, t0 + 5 * SLOT)
    assert best_window([]) is None


def test_level_bounds():
    assert [level(x) for x in (-1, 0.4, 0.5, 2.6, 9)] == [0, 0, 1, 3, 3]
