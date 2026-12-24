"""Turn camera frames into congestion scores, 0 (free) to 3 (full).

Per lane polygon: pool YOLOX's inner features and simple texture numbers, then
a small support-vector regressor, trained on hand-labelled frames, scores it.
Counting boxes alone fails at night and in rain, where cars are only glare.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent.parent
CAMERAS = json.loads((ROOT / "config" / "cameras.json").read_text(encoding="utf-8"))
SHAPE = (1080, 1920)
NET = 640
BINS = 8


def feature_model(source: Path) -> Path:
    """YOLOX with the inputs of its detection head exposed as extra outputs."""
    out = source.with_name(source.stem + "_feat.onnx")
    if not out.exists():
        import onnx

        m = onnx.shape_inference.infer_shapes(onnx.load(str(source)))
        info = {v.name: v for v in m.graph.value_info}
        convs = [n for n in m.graph.node if n.op_type == "Conv"]
        # The head ends in three identical groups of eight convolutions.
        m.graph.output.extend(info[convs[i].input[0]] for i in (-24, -16))
        onnx.save(m, str(out))
    return out


def _tiles(rois: dict[str, np.ndarray], size: int) -> list[tuple[int, int]]:
    road = np.zeros(SHAPE, np.uint8)
    cv2.fillPoly(road, list(rois.values()), 1)
    step, (h, w) = int(size * 0.75), SHAPE
    ys = sorted({min(y, h - size) for y in range(0, h, step)})
    xs = sorted({min(x, w - size) for x in range(0, w, step)})
    return [(x, y) for y in ys for x in xs if road[y:y + size, x:x + size].mean() >= 0.01]


def _along(poly: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pixels of a polygon, and which of BINS equal lengths of road each is in."""
    mask = np.zeros(SHAPE, np.uint8)
    cv2.fillPoly(mask, [poly], 1)
    ys, xs = np.nonzero(mask)
    p = np.stack([xs, ys], 1).astype(np.float32)
    p -= p.mean(0)
    t = p @ np.linalg.svd(p[::50], full_matrices=False)[2][0]
    return ys, xs, np.digitize(t, np.linspace(t.min(), t.max() + 1e-3, BINS + 1)) - 1


def quality(bgr: np.ndarray) -> np.ndarray:
    """Contrast and sharpness of a frame, then a tiny thumbnail."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    thumb = cv2.resize(g, (32, 18), interpolation=cv2.INTER_AREA).ravel()
    return np.r_[g.std(), lap.std(), np.percentile(g, [5, 95]), thumb].astype(np.float32)


def readable(q: np.ndarray) -> bool:
    """False for thick fog, heavy rain or a blank picture: no cars to see, not an empty road."""
    return not (q[0] < 20 and q[1] < 10.4)


class Meter:
    def __init__(self, weights: Path = ROOT / "config" / "model.npz", net: Path = ROOT / "models" / "yolox_s.onnx",
                 cameras: tuple[str, ...] = tuple(CAMERAS)):
        want, have = ["DmlExecutionProvider", "CPUExecutionProvider"], ort.get_available_providers()
        self.net = ort.InferenceSession(str(feature_model(net)), providers=[p for p in want if p in have])
        self.input = self.net.get_inputs()[0].name
        self.weights = dict(np.load(weights)) if weights.exists() else {}
        self.plan = {}
        for cam in cameras:
            cfg = CAMERAS[cam]
            rois, size = {k: np.array(v, np.int32) for k, v in cfg["rois"].items()}, cfg["tile"]
            masks = {k: cv2.fillPoly(np.zeros(SHAPE, np.uint8), [p], 1).astype(np.float32) for k, p in rois.items()}
            tiles = []
            for x, y in _tiles(rois, size):
                pools = {}
                for k, m in masks.items():
                    big = cv2.resize(m[y:y + size, x:x + size], (NET, NET))
                    pools[k] = [cv2.resize(big, (n, n), interpolation=cv2.INTER_AREA).ravel() for n in (80, 40)]
                tiles.append((x, y, pools))
            self.plan[cam] = size, tiles, {k: _along(p) for k, p in rois.items()}

    def features(self, bgr: np.ndarray, cam: str) -> dict[str, np.ndarray]:
        if bgr.shape[:2] != SHAPE:
            raise ValueError(f"unexpected frame size {bgr.shape[:2]}")
        size, tiles, along = self.plan[cam]
        acc = {}
        for x, y, pools in tiles:
            blob = cv2.resize(bgr[y:y + size, x:x + size], (NET, NET)).transpose(2, 0, 1)[None].astype(np.float32)
            maps = [m[0].reshape(m.shape[1], -1) for m in self.net.run(None, {self.input: blob})[1:]]
            for k, weights in pools.items():
                for i, (f, w) in enumerate(zip(maps, weights)):
                    if w.sum() >= 1:
                        a = acc.setdefault((k, i), [0.0, 0.0, 0.0])
                        a[0] += w.sum()
                        a[1] = a[1] + f @ w
                        a[2] = a[2] + (f * f) @ w
        out = {}
        texture = _texture(bgr, along)
        for k in along:
            parts = []
            for i in (0, 1):
                n, s, ss = acc[k, i]
                mean = s / n
                parts += [mean, np.sqrt(np.maximum(ss / n - mean * mean, 0))]
            out[k] = np.concatenate(parts + [texture[k]]).astype(np.float32)
        return out

    def scores(self, features: dict[str, np.ndarray]) -> dict[str, float]:
        return {k: float(predict(self.weights, k, f[None])[0]) for k, f in features.items()}


def _texture(bgr: np.ndarray, along: dict) -> dict[str, np.ndarray]:
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    f = g.astype(np.float32)

    def spread(n: int) -> np.ndarray:
        return np.sqrt(np.maximum(cv2.blur(f * f, (n, n)) - cv2.blur(f, (n, n)) ** 2, 0))

    s9 = spread(9)
    maps = [s9 > 14, s9 > 8, s9, spread(25), g > 235, f, g < 60, cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[..., 1]]
    out = {}
    for k, (ys, xs, b) in along.items():
        n, v = np.bincount(b, minlength=BINS), []
        for m in maps:
            p = np.bincount(b, weights=m[ys, xs].astype(float), minlength=BINS) / n
            v += [p.mean(), *np.sort(p)[[1, 4, 6]]]
        out[k] = np.array(v)
    return out


N_TEXTURE = 32


def scale(x: np.ndarray, mean: np.ndarray, sd: np.ndarray) -> np.ndarray:
    """Standardise, then give the network features and the texture their weight."""
    n = x.shape[1] - N_TEXTURE
    w = np.r_[np.full(n, 1 / np.sqrt(n)), np.full(N_TEXTURE, np.sqrt(0.5 / N_TEXTURE))]
    return (x - mean) / sd * w


def predict(w: dict, key: str, x: np.ndarray) -> np.ndarray:
    z, sv = scale(x, w[key + ":mean"], w[key + ":sd"]), w[key + ":sv"]
    d = (z * z).sum(1)[:, None] + (sv * sv).sum(1) - 2 * z @ sv.T
    y = np.exp(-w[key + ":gamma"] * d) @ w[key + ":coef"] + w[key + ":bias"]
    return np.clip(y, 0, 3)


RULE = 2  # raise it when routes() changes, so that stored history made by the old rule is dropped


def routes(s: dict[str, float]) -> dict[str, float | None]:
    """Combine lanes into the four directions. A missing camera gives None."""
    get = s.get
    out = {"w_jb2sg": get("w_jb2sg_bridge"), "t_jb2sg": get("t_jb2sg_bridge"), "w_sg2jb": None, "t_sg2jb": None}
    # The worse of the checkpoint approach and the bridge counts: with a free
    # approach, the queue can still stand on the bridge. The approach alone is at
    # most a queue. It is full once the queue reaches back onto the expressway.
    road, ramp, tail = get("w_sg2jb_road"), get("w_sg2jb_ramp"), get("w_sg2jb_bke")
    if None not in (road, ramp, tail):
        near, bridge = min(2.0, max(road, ramp)), get("w_sg2jb_bridge") or 0.0
        out["w_sg2jb"] = 3.0 if tail >= 1.5 else max(near, bridge)
    road, tail = get("t_sg2jb_road"), get("t_sg2jb_aye_car")
    if None not in (road, tail):
        out["t_sg2jb"] = 3.0 if tail >= 1.5 else min(2.0, road)
    return out
