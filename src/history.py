"""Scores per 30-minute slot, as a compact JSON file.

    python src/history.py      turn data/backfill/*.npz into config/seed.json

A score is kept as one character: 0 to 60 for 0.00 to 3.00, "." for no data.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from forecast import ROUTES, SGT, SHOWN, SLOT

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "config" / "seed.json"
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
WEEKS = 12

History = dict[datetime, dict[str, float]]


def dump(history: History, model: str) -> dict:
    start, end = min(history), max(history)
    n = int((end - start) / SLOT) + 1
    out = {"model": model, "start": start.isoformat()}
    for r in SHOWN:
        scores = (history.get(start + i * SLOT, {}).get(r) for i in range(n))
        out[r] = "".join("." if s is None else CHARS[round(min(3.0, max(0.0, s)) * 20)] for s in scores)
    return out


def parse(d: dict) -> History:
    start, out = datetime.fromisoformat(d["start"]).astimezone(SGT), {}
    for r in SHOWN:
        for i, c in enumerate(d[r]):
            if c != ".":
                out.setdefault(start + i * SLOT, {})[r] = CHARS.index(c) / 20
    return out


def trim(history: History, now: datetime) -> History:
    return {t: v for t, v in history.items() if now - timedelta(weeks=WEEKS) <= t <= now}


def from_backfill(folder: Path = ROOT / "data" / "backfill") -> History:
    """Score the stored numbers with the current model."""
    from measure import CAMERAS, predict, readable, routes

    weights, out = dict(np.load(ROOT / "config" / "model.npz")), {}
    x = {}
    for p in sorted(folder.glob("*.npz")):
        with np.load(p) as z:
            data = {k: z[k] for k in z.files}
        for slot in data["slots"].tolist():
            for cam, cfg in CAMERAS.items():
                q = data.get(f"{slot}|{cam}|q")
                if q is not None and readable(q):
                    for k in cfg["rois"]:
                        x.setdefault(k, []).append((slot, data[f"{slot}|{k}"]))
    lanes = {}
    for k, rows in x.items():
        for (slot, _), s in zip(rows, predict(weights, k, np.stack([f for _, f in rows]).astype(np.float32))):
            lanes.setdefault(slot, {})[k] = float(s)
    for slot, s in lanes.items():
        row = {r: v for r, v in routes(s).items() if v is not None}
        if row:
            out[datetime.fromtimestamp(slot, SGT)] = row
    return out


def model_id() -> str:
    import hashlib

    from measure import RULE

    h = hashlib.sha256(str(RULE).encode())
    for name in ("model.npz", "cameras.json"):
        # Git may change line endings, so ignore them.
        h.update((ROOT / "config" / name).read_bytes().replace(b"\r\n", b"\n") if name.endswith("json") else (ROOT / "config" / name).read_bytes())
    return h.hexdigest()[:12]


if __name__ == "__main__":
    h = from_backfill()
    SEED.write_text(json.dumps(dump(h, model_id()), indent=0), encoding="utf-8")
    print(len(h), "slots,", SEED.stat().st_size // 1024, "KB;", {r: sum(r in v for v in h.values()) for r in ROUTES})
