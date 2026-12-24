"""Fetch LTA checkpoint camera frames from data.gov.sg (live or historical)."""
from __future__ import annotations

import io
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image

API = "https://api.data.gov.sg/v1/transport/traffic-images"
IMAGE_HOST = "images.data.gov.sg"
SGT = timezone(timedelta(hours=8))
UA = {"User-Agent": "jb-sg-checkpoint/1.0"}

# The published limit without a key is 6 calls per 10 s; stay under it.
_API_GAP = 2.0
_lock = threading.Lock()
_last_call = 0.0


def _get(url: str, tries: int = 4, timeout: int = 30) -> bytes:
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
        time.sleep(3 * 2**attempt)
    raise RuntimeError("unreachable")


def list_frames(when: datetime | None = None) -> dict[str, tuple[datetime, str]]:
    """Return {camera_id: (taken_at, image_url)} at `when` (SGT), or now."""
    global _last_call
    with _lock:
        wait = _last_call + _API_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()
    url = API
    if when is not None:
        stamp = when.astimezone(SGT).strftime("%Y-%m-%dT%H:%M:%S")
        url += "?" + urllib.parse.urlencode({"date_time": stamp})
    items = json.loads(_get(url)).get("items") or [{}]
    out = {}
    for cam in items[0].get("cameras", []):
        if urllib.parse.urlparse(cam["image"]).hostname == IMAGE_HOST:
            out[cam["camera_id"]] = (datetime.fromisoformat(cam["timestamp"]), cam["image"])
    return out


def load_image(url: str) -> Image.Image:
    """Download one frame into memory. Raises on a truncated or non-image body."""
    im = Image.open(io.BytesIO(_get(url)))
    im.load()
    return im.convert("RGB")


def grab(cams, when: datetime | None = None, max_gap: timedelta = timedelta(minutes=10)) -> dict[str, tuple[datetime, np.ndarray]]:
    """{camera: (taken_at, BGR frame)}. Leaves out cameras that are missing, broken or too old."""
    frames, out = list_frames(when), {}
    target = when or datetime.now(SGT)
    for cam in cams:
        if cam not in frames or abs(frames[cam][0] - target) > max_gap:
            continue
        try:
            out[cam] = frames[cam][0], np.asarray(load_image(frames[cam][1]))[..., ::-1].copy()
        except Exception as e:
            print("image failed", target, cam, type(e).__name__, flush=True)
    return out
