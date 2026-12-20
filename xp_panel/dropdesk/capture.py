"""Live client pixels and offline inputs. No capture is saved by default."""

import math
import re
from collections.abc import Iterator
from pathlib import Path

import cv2
import mss
import numpy as np
from PIL import Image

from .windows import Window, WindowError, geometry

FORMATS = {".png", ".jpg", ".jpeg", ".bmp"}
VIDEOS = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
INTERVAL = 1 / 3


def load_image(path: Path):
    if path.suffix.lower() not in FORMATS or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Нужен PNG, JPEG или BMP до 32 МБ")
    with Image.open(path) as img:
        if img.width * img.height > 34_000_000 or min(img.size) < 16:
            raise ValueError("Неподдерживаемый размер изображения")
    frame = cv2.imdecode(
        np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION
    )
    if frame is None:
        raise ValueError("Файл изображения повреждён")
    return frame


def ordered_paths(folder: Path) -> list[Path]:
    def key(p):
        return [int(s) if i % 2 else s for i, s in enumerate(re.split("([0-9]+)", p.name.lower()))]

    return sorted((p for p in folder.iterdir() if p.suffix.lower() in FORMATS and p.is_file()), key=key)


def replay(path: Path, start=0) -> Iterator[np.ndarray]:
    """Sample a local video at about 3 fps. Folders contain one file per step."""
    if path.is_dir():
        items = ordered_paths(path)
        if not items:
            raise ValueError("В папке нет изображений")
        for p in items[start:]:
            yield load_image(p)
        return
    if not path.is_file() or path.suffix.lower() not in VIDEOS:
        raise ValueError("Выберите локальный видеофайл или папку с кадрами")
    video = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not video.isOpened():
            raise ValueError("OpenCV не открыл видео. Попробуйте папку с кадрами")
        fps = video.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or not 1 <= fps <= 500:
            raise ValueError("Не удалось определить частоту кадров видео")
        step = max(1, round(fps * INTERVAL))
        if start > 0 and not video.set(cv2.CAP_PROP_POS_FRAMES, start * step):
            raise ValueError("Не удалось продолжить видео с нужного места")
        while True:
            ok, frame = video.read()
            if not ok:
                return
            if frame.shape[0] * frame.shape[1] > 34_000_000:
                raise ValueError("Слишком большой кадр")
            yield frame
            for _ in range(step - 1):
                if not video.grab():
                    return
    finally:
        video.release()


class LiveCapture:
    def __init__(self, target: Window):
        self.target = target
        self.source = mss.mss()

    def grab(self):
        x, y, w, h = area = geometry(self.target)
        screen = self.source.monitors[0]
        if (
            x < screen["left"]
            or y < screen["top"]
            or x + w > screen["left"] + screen["width"]
            or y + h > screen["top"] + screen["height"]
        ):
            raise WindowError("Часть окна вне рабочего стола. Переместите CS2 целиком на экран")
        shot = self.source.grab({"left": x, "top": y, "width": w, "height": h})
        if geometry(self.target) != area:
            raise WindowError("Окно переместилось во время снимка. Повторите захват")
        frame = cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2BGR)
        if frame[::8, ::8].std() < 1:
            raise WindowError("Пустой кадр. Проверьте видимость CS2 и оконный режим")
        return frame

    def close(self):
        self.source.close()


class FrameGuard:
    """Stop trusting a stream when the whole image freezes for too long."""

    def __init__(self, seconds=12.0):
        self.seconds = seconds
        self.last = None
        self.changed = 0

    def check(self, frame, at):
        tiny = cv2.resize(frame, (120, 66), interpolation=cv2.INTER_AREA)
        if self.last is None or not np.array_equal(tiny, self.last):
            self.changed = at
            self.last = tiny
        elif at - self.changed >= self.seconds:
            raise WindowError("Изображение не меняется. Проверьте окно CS2 и возобновите наблюдение")
