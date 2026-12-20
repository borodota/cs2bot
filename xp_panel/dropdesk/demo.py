"""Synthetic integration fixture. These coordinates never enter a user's calibration."""

from functools import lru_cache

import cv2
import numpy as np

from .calibration import Box, Calibration

WIDTH, HEIGHT = 1120, 570
STAGES = {
    "menu": "PROFILE",
    "search": "SEARCH",
    "accept": "READY?",
    "loading": "LOADING",
    "game": "IN GAME",
    "respawn": "RESPAWN",
    "result": "RESULTS",
}
DIGITS = {"level": (205, 245, 114, 80), "xp": (400, 245, 188, 80), "left": (718, 245, 193, 80)}
MARKER = (56, 48, 210, 56)
BARS = (205, 387, 703, 16)


def word(im, text, xy, size, color, weight=1):
    cv2.putText(im, text, xy, cv2.FONT_HERSHEY_DUPLEX, size, color, weight, cv2.LINE_AA)


def make_frame(key, level=10, xp=4700):
    im = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    x, y = np.meshgrid(np.linspace(0, 1, WIDTH), np.linspace(0, 1, HEIGHT))
    v = np.exp(-((x - 0.86) ** 2 + (y - 0.45) ** 2) * 6)
    im[:] = np.stack((31 + v * 9, 24 + v * 23, 18 + v * 9), axis=-1).astype("uint8")
    main = (83, 251, 186)
    white = (248, 247, 242)
    sub = (161, 152, 138)
    for i in range(-400, 1250, 54):
        cv2.line(im, (i, 0), (i + 570, 570), (43, 42, 36), 1, cv2.LINE_AA)
    cv2.rectangle(im, (30, 28), (WIDTH - 30, HEIGHT - 29), (74, 77, 66), 1)
    word(im, STAGES[key], (62, 90), 1.2, main, 2)
    word(im, "DROP DESK   /   TEST SIGNAL", (754, 84), 0.61, sub)
    cv2.line(im, (62, 123), (WIDTH - 62, 123), (62, 65, 57), 1)
    if key in ("menu", "result"):
        cv2.rectangle(im, (130, 174), (990, 462), (29, 27, 23), -1)
        for tag, (x, y, w, h), number in zip(
            ("RANK", "PROFILE XP", "TO NEXT RANK"), DIGITS.values(), (level, xp, 5000 - xp)
        ):
            word(im, tag, (x, y - 11), 0.56, sub)
            word(im, str(number), (x + 8, y + 59), 1.65, white, 3)
        x, y, w, h = BARS
        cv2.rectangle(im, (x, y), (x + w, y + h), (58, 57, 51), -1)
        cv2.rectangle(im, (x, y), (x + round(w * xp / 5000), y + h), main, -1)
        word(im, "0", (x, y + 45), 0.51, sub)
        word(im, "5 000 XP", (x + w - 76, y + 45), 0.51, sub)
    else:
        for i in range(3):
            cv2.circle(im, (560, 280), 70 + i * 26, (63, 74, 60), 1, cv2.LINE_AA)
        word(im, "DM", (519, 302), 1.65, main, 3)
        word(im, "DEATHMATCH     /     SAMPLE 01", (375, 452), 0.7, white)
    word(im, "SIMULATED DATA     +     NO CONNECTION TO CS2", (62, 517), 0.5, sub)
    return im


@lru_cache(maxsize=12)
def still(*args):
    return make_frame(*args)


def calibration():
    cal = Calibration(map_name="Учебный пример")
    for key in STAGES:
        cal.assign(key, Box.from_pixels(*MARKER, WIDTH, HEIGHT), still(key))
    for key, rect in DIGITS.items():
        box = Box.from_pixels(*rect, WIDTH, HEIGHT)
        cal.assign(key, box, still("menu"))
        cal.assign("end_" + key, box, still("result"))
    cal.assign("bar", Box.from_pixels(*BARS, WIDTH, HEIGHT), still("menu"))
    return cal


def demo_frames():
    for key, count in (
        ("menu", 6),
        ("search", 4),
        ("accept", 4),
        ("loading", 4),
        ("game", 8),
        ("respawn", 4),
        ("game", 6),
        ("result", 4),
    ):
        for _ in range(count):
            yield still(key).copy()
    for xp in (28, 70, 120, 165, 180, 180, 180, 180, 180, 180, 180, 180, 180, 180, 180):
        yield still("result", 11, xp).copy()
