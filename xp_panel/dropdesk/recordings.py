"""Offline comparison of two manually selected recorded views."""

from dataclasses import dataclass

import cv2
import numpy as np


def compact(frame):
    h, w = frame.shape[:2]
    factor = min(1.0, 960 / w, 600 / h)
    return cv2.resize(frame, (round(factor * w), round(factor * h)), interpolation=cv2.INTER_AREA)


def encode_frame(frame):
    ok, buf = cv2.imencode(".png", compact(frame))
    if not ok:
        raise ValueError("Не удалось сохранить кадр")
    return buf.tobytes()


def decode_frame(data):
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("Кадр повреждён")
    return frame


@dataclass(frozen=True)
class Similarity:
    note: str
    matches: int
    inliers: int
    fraction: float
    changed: float

    @property
    def reliable(self):
        return self.inliers >= 12 and self.fraction >= 0.55


def compare(first, second, note=""):
    """RANSAC inlier score only. No transform or directional signal is exported."""
    images = [cv2.cvtColor(compact(img), cv2.COLOR_BGR2GRAY) for img in (first, second)]
    small = [cv2.resize(g, (144, 80), interpolation=cv2.INTER_AREA) for g in images]
    changed = float((cv2.absdiff(*small) > 18).mean())
    detector = cv2.ORB_create(nfeatures=900)
    (pa, da), (pb, db) = [detector.detectAndCompute(g, None) for g in images]
    if da is None or db is None or len(db) < 2:
        return Similarity(note, 0, 0, 0, changed)
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
    good = [pair[0] for pair in matches if len(pair) == 2 and pair[0].distance < 0.72 * pair[1].distance]
    inliers = 0
    if len(good) >= 12:
        a = np.float32([pa[m.queryIdx].pt for m in good])
        b = np.float32([pb[m.trainIdx].pt for m in good])
        _, mask = cv2.findHomography(a, b, cv2.RANSAC, 4.0)
        if mask is not None:
            inliers = int(mask.sum())
    return Similarity(note, len(good), inliers, inliers / max(1, len(good)), changed)


def best_match(frame, records):
    candidates = [compare(frame, decode_frame(r["png"]), r["label"]) for r in records]
    return max(candidates, key=lambda x: (x.reliable, x.inliers, x.fraction), default=None)
