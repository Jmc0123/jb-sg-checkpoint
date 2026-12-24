import io
import json
import sys
import urllib.error
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import fetch


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)


def reply(monkeypatch, *bodies):
    """Serve the given bodies in order; an exception in the list is raised."""
    queue, seen = list(bodies), []

    def urlopen(req, timeout):
        seen.append(req.full_url)
        b = queue.pop(0)
        if isinstance(b, Exception):
            raise b
        return io.BytesIO(b)

    monkeypatch.setattr(fetch.urllib.request, "urlopen", urlopen)
    return seen


def err(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def cam(i, host="images.data.gov.sg"):
    return {"camera_id": i, "timestamp": "2026-12-18T07:01:06+08:00", "image": f"https://{host}/a.jpg"}


def test_retries_when_rate_limited(monkeypatch):
    seen = reply(monkeypatch, err(429), json.dumps({"items": [{"cameras": [cam("2701")]}]}).encode())
    frames = fetch.list_frames(datetime(2026, 12, 18, 7, tzinfo=fetch.SGT))
    assert list(frames) == ["2701"] and len(seen) == 2
    assert "date_time=2026-12-18T07%3A00%3A00" in seen[0]


def test_gives_up_on_a_lasting_failure(monkeypatch):
    reply(monkeypatch, *[err(503)] * 4)
    with pytest.raises(urllib.error.HTTPError):
        fetch.list_frames()


def test_empty_reply_and_foreign_host(monkeypatch):
    reply(monkeypatch, b'{"items": []}', json.dumps({"items": [{"cameras": [cam("1", "evil.example")]}]}).encode())
    assert fetch.list_frames() == {}
    assert fetch.list_frames() == {}


def test_truncated_image_is_an_error(monkeypatch):
    buf = io.BytesIO()
    Image.effect_noise((200, 200), 90).save(buf, "JPEG")
    reply(monkeypatch, buf.getvalue()[: len(buf.getvalue()) // 2])
    with pytest.raises(OSError):
        fetch.load_image("https://images.data.gov.sg/a.jpg")
