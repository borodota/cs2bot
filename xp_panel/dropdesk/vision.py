"""Read the user's small, fixed UI crops. No score-to-XP conversion."""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from tesserocr import PSM, PyTessBaseAPI

from .calibration import SCREENS, Calibration, signature
from .domain import LEVEL_XP, Observation, Reading, Stage

RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets"
DATA = RESOURCES / "tessdata"


def number(value, maximum):
    """Reject guesswork such as a score, two numbers, a partial fraction or a missing digit."""
    text = value.strip()
    if not re.fullmatch(r"(?:[0-9]{1,4}|[0-9][,.\s][0-9]{3})", text):
        return None
    n = int(re.sub(r"\D", "", text))
    return n if 0 <= n <= maximum else None


def prepare(crop):
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = min(5, 76 / h, 1800 / w)
    out = cv2.resize(
        gray, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_CUBIC
    )
    if np.percentile(out, 98) - np.percentile(out, 2) < 20:
        return None
    binary = cv2.threshold(out, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    if np.mean(binary) < 127:
        binary = 255 - binary
    return cv2.copyMakeBorder(binary, 14, 14, 18, 18, cv2.BORDER_CONSTANT, value=255)


class TextReader:
    """One reader per processing thread. Each API object stays on its owner thread."""

    MIN_CONFIDENCE = 70

    def __init__(self):
        self.apis = {}

    def text(self, crop, language="eng", numeric=True):
        image = prepare(crop)
        if image is None:
            return ""
        key = "digits" if numeric else language
        if key not in self.apis:
            api = PyTessBaseAPI(
                path="assets/tessdata" if DATA.parent.parent == Path.cwd() else str(DATA),
                lang="eng" if numeric else language,
                psm=PSM.SINGLE_LINE if numeric else PSM.SINGLE_BLOCK,
            )
            if numeric:
                api.SetVariable("tessedit_char_whitelist", "0123456789.,:/")
            self.apis[key] = api
        api = self.apis[key]
        h, w = image.shape
        api.SetImageBytes(image.tobytes(), w, h, 1, w)
        value = " ".join(api.GetUTF8Text().split())
        if numeric and api.MeanTextConf() < self.MIN_CONFIDENCE:
            value = ""
        api.Clear()
        return value

    def close(self):
        for api in self.apis.values():
            api.End()
        self.apis.clear()


@dataclass
class Analysis:
    evidence: Observation
    frame: np.ndarray
    scores: dict[str, float] = field(default_factory=dict)
    text: dict[str, str] = field(default_factory=dict)
    detail: str = ""


class Recognizer:
    MIN_MATCH = 0.81
    MARGIN = 0.07

    def __init__(self, cal: Calibration, reader=None):
        self.cal = cal
        self.reader = reader or TextReader()
        self.markers = {key: cal.marker(key) for key in cal.templates}

    def classify(self, frame):
        scores = {}
        for key, ref in self.markers.items():
            sample = signature(self.cal.boxes[key].crop(frame))
            if sample.std() < 5:
                scores[key] = 0.0
                continue
            score = cv2.matchTemplate(sample, ref, cv2.TM_CCOEFF_NORMED)[0, 0]
            scores[key] = max(0.0, float(score))
        ranking = sorted(scores, key=scores.get, reverse=True)
        if not ranking or scores[ranking[0]] < self.MIN_MATCH:
            return None, scores
        if len(ranking) > 1 and scores[ranking[0]] - scores[ranking[1]] < self.MARGIN:
            return None, scores
        return SCREENS[ranking[0]], scores

    def analyze(self, frame, seq, *, diagnostic=False, training=False):
        self.cal.bind_size((frame.shape[1], frame.shape[0]))
        screen, scores = self.classify(frame)
        values = {}

        def read(key):
            if key not in self.cal.boxes:
                return ""
            if key not in values:
                crop = self.cal.boxes[key].crop(frame)
                values[key] = self.reader.text(crop, self.cal.language, key not in SCREENS)
            return values[key]

        if diagnostic:
            for key in self.cal.boxes:
                if key != "bar":
                    read(key)
        reading, detail = None, ""
        if not training and screen in (Stage.MENU, Stage.RESULT):
            prefix = "end_" if screen == Stage.RESULT else ""
            if prefix + "level" in self.cal.boxes and prefix + "xp" in self.cal.boxes:
                level = number(read(prefix + "level"), 40)
                xp = number(read(prefix + "xp"), LEVEL_XP - 1)
                if level and xp is not None:
                    reading = Reading(level, xp)
                    if prefix + "left" in self.cal.boxes:
                        left = number(read(prefix + "left"), LEVEL_XP)
                        if left != LEVEL_XP - xp:
                            reading = None
                            detail = "Текущий XP и остаток не составляют 5 000"
                else:
                    detail = "Не видны обе цифры профиля"
            elif screen == Stage.RESULT:
                detail = "Откройте в меню свой профиль с рангом и XP"
        return Analysis(Observation(seq, screen, reading), frame, scores, values, detail)


def review_image(analysis: Analysis, cal: Calibration) -> bytes | None:
    """Compose only rank and XP crops for a paused review. No full-window history."""
    prefix = "end_" if analysis.evidence.screen == Stage.RESULT and "end_xp" in cal.boxes else ""
    strips = []
    for name in ("level", "xp", "left"):
        if (box := cal.boxes.get(prefix + name)) is not None:
            crop = box.crop(analysis.frame)
            h, w = crop.shape[:2]
            scale = min(4, 72 / h, 390 / w)
            scaled = cv2.resize(crop, (max(1, round(w * scale)), max(1, round(h * scale))))
            cell = np.full((110, 414, 3), (29, 26, 24), dtype=np.uint8)
            cv2.putText(
                cell,
                name.upper(),
                (12, 21),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (200, 220, 200),
                1,
                cv2.LINE_AA,
            )
            cell[28 : 28 + scaled.shape[0], 12 : 12 + scaled.shape[1]] = scaled
            strips.append(cell)
    if not strips:
        return None
    good, buf = cv2.imencode(".png", np.hstack(strips))
    return buf.tobytes() if good else None
