"""Fit the lane scorers on hand labels, and test them on slots kept apart.

    python src/train.py            cross-validation on the training slots only
    python src/train.py --test     also score the held-out slots, and save the model

Needs the labelled frames in samples/label/{slot}_{camera}.jpg (not in the repo).
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from sklearn.model_selection import KFold
from sklearn.svm import SVR

from forecast import ROUTES, level
from measure import CAMERAS, ROOT, Meter, predict, routes, scale

LABELS = {k: {int(i): x for i, x in v.items()} for k, v in json.loads((ROOT / "tests" / "labels.json").read_text()).items() if k[0] != "_"}
CACHE = ROOT / "samples" / "features.npz"
C, GAMMA = 30, 0.25
# Taken within two hours of a held-out slot, so nearly the same scene: never trained on.
TOO_CLOSE = {4, 14, 122, 127, 130, 135, 139, 141, 173, 225, 231, 234, 244, 250, 254}


def held_out(i: int) -> bool:
    return i % 2 == 1 if i < 24 else i < 200 and i % 8 in (1, 4, 6)


def load_features() -> dict[tuple[str, int], np.ndarray]:
    old = dict(np.load(CACHE)) if CACHE.exists() else {}
    slots = sorted(next(iter(LABELS.values())))
    todo = [(c, i, p) for c, cfg in CAMERAS.items() for i in slots
            if f"{next(iter(cfg['rois']))}|{i}" not in old and (p := ROOT / "samples" / "label" / f"{i:02d}_{c}.jpg").exists()]
    if todo:
        meter = Meter()
        with ThreadPoolExecutor(4) as pool:
            # imdecode, because imread fails on non-ASCII Windows paths.
            for (c, i, _), im in zip(todo, pool.map(lambda t: cv2.imdecode(np.fromfile(t[2], np.uint8), 1), todo)):
                old.update({f"{k}|{i}": v for k, v in meter.features(im, c).items()})
        np.savez_compressed(CACHE, **old)
    return {(k.split("|")[0], int(k.split("|")[1])): v for k, v in old.items()}


def fit(key: str, x: np.ndarray, y: np.ndarray) -> dict[str, np.ndarray]:
    mean, sd = x.mean(0), x.std(0) + 1e-3 * np.abs(x).max() + 1e-9
    m = SVR(C=C, gamma=GAMMA, epsilon=0.1).fit(scale(x, mean, sd), y)
    w = dict(mean=mean, sd=sd, sv=m.support_vectors_, coef=m.dual_coef_[0], bias=m.intercept_[0], gamma=GAMMA)
    return {f"{key}:{k}": np.asarray(v, np.float32) for k, v in w.items()}


def report(name: str, scores: dict[int, dict[str, float]]) -> bool:
    print(f"\n{name}")
    pairs = []
    for r in ROUTES:
        rows = []
        for i, s in scores.items():
            want = routes({k: LABELS[k].get(i) for k in LABELS if LABELS[k].get(i) is not None})[r]
            got = routes(s)[r]
            if want is not None and got is not None:
                rows.append((i, int(want), level(got)))
        pairs += rows
        wrong = [t for t in rows if t[1] != t[2]]
        print(f"  {r}: {np.mean([a == b for _, a, b in rows]):.1%} of {len(rows)}; wrong (slot, hand, model): {wrong}")
    exact = np.mean([a == b for _, a, b in pairs])
    missed, far = sum(a == 3 and b == 0 for _, a, b in pairs), sum(abs(a - b) > 1 for _, a, b in pairs)
    print(f"  all: {exact:.1%} exact of {len(pairs)}; more than one level off: {far}; full seen as free: {missed}")
    return exact >= 0.85 and missed == 0


def main() -> None:
    feats, cv, test, weights = load_features(), {}, {}, {}
    for k, lab in LABELS.items():
        ids = np.array([i for i, v in lab.items() if v is not None and (k, i) in feats and i not in TOO_CLOSE])
        x, y = np.array([feats[k, i] for i in ids]), np.array([lab[i] for i in ids], float)
        out = np.array([held_out(i) for i in ids])
        tx, ty, p = x[~out], y[~out], np.zeros((~out).sum())
        for seed in range(3):
            for a, b in KFold(10, shuffle=True, random_state=seed).split(tx):
                p[b] += predict(fit(k, tx[a], ty[a]), k, tx[b]) / 3
        for i, s in zip(ids[~out], p):
            cv.setdefault(int(i), {})[k] = float(s)
        print(f"{k:16} n={len(ty)} exact {np.mean([level(s) == t for s, t in zip(p, ty)]):.2f} mean error {np.abs(p - ty).mean():.2f}")
        weights |= fit(k, tx, ty)
        if "--test" in sys.argv:
            for i, s in zip(ids[out], predict(weights, k, x[out])):
                test.setdefault(int(i), {})[k] = float(s)
    report("Cross-validation, training slots", cv)
    if test:
        print("PASS" if report("Held-out slots", test) else "FAIL", "(needs 85% exact, no full seen as free)")
        np.savez_compressed(ROOT / "config" / "model.npz", **weights)


if __name__ == "__main__":
    main()
