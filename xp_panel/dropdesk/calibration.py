"""Per-profile HUD calibration. Nothing here assumes a particular CS2 layout."""

import base64
import json
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from .domain import Stage

SCREENS = {
    "menu": Stage.MENU,
    "search": Stage.SEARCH,
    "accept": Stage.ACCEPT,
    "loading": Stage.LOADING,
    "game": Stage.PLAY,
    "respawn": Stage.RESPAWN,
    "result": Stage.RESULT,
}

LABELS = {
    "menu": "Меню профиля",
    "level": "Ранг",
    "xp": "Текущий XP",
    "game": "Игра",
    "result": "Итоги",
    "left": "XP до ранга",
    "bar": "Шкала XP",
    "search": "Поиск",
    "accept": "Принятие",
    "loading": "Загрузка",
    "timer": "Таймер",
    "hp": "Здоровье",
    "ammo": "Боезапас",
    "respawn": "Возрождение",
    "end_level": "Ранг в итогах",
    "end_xp": "XP в итогах",
    "end_left": "До ранга в итогах",
}
REQUIRED = ("menu", "level", "xp", "game", "result")

HELP = {
    "menu": "Откройте подсказку со своим XP. Выделите постоянную подпись рядом с опытом, без цифр.",
    "game": "Выделите неподвижный значок интерфейса DM, который виден во время игры. Не включайте меняющийся счёт.",
    "result": "Выделите заголовок конца матча, без таблицы счёта. Если в итогах нет ранга и XP, после матча откройте профиль.",
    "bar": "Выделите полосу целиком. Она нужна для визуальной сверки. Из длины полосы XP не вычисляется.",
    "timer": "Выделите только время в формате ММ:СС. Значение доступно при проверке кадра.",
    "hp": "Выделите только цифры здоровья. Значение доступно при проверке кадра.",
    "ammo": "Выделите только цифры боезапаса. Значение доступно при проверке кадра.",
}


def guidance(key):
    if key in HELP:
        return HELP[key]
    if key in SCREENS:
        return "Выделите постоянную надпись или значок, видимый только на этом этапе. Динамические числа не включайте."
    context = "итогов" if key.startswith("end_") else "профиля"
    value = {"level": "ранга 1–40", "xp": "текущего XP без /5000", "left": "остатка XP до ранга"}[
        key.removeprefix("end_")
    ]
    return f"На экране {context} выделите только цифры {value}. Оставьте небольшой отступ. Не используйте очки матча."


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    def __post_init__(self):
        if not (
            0 <= self.x < 1
            and 0 <= self.y < 1
            and 0 < self.w <= 1
            and 0 < self.h <= 1
            and self.x + self.w <= 1.000001
            and self.y + self.h <= 1.000001
        ):
            raise ValueError("Область выходит за границы кадра")

    @classmethod
    def from_pixels(cls, x, y, w, h, width, height):
        return cls(x / width, y / height, w / width, h / height)

    def pixels(self, width, height):
        x1, y1 = round(self.x * width), round(self.y * height)
        x2, y2 = round((self.x + self.w) * width), round((self.y + self.h) * height)
        return x1, y1, x2 - x1, y2 - y1

    def crop(self, bgr):
        x, y, w, h = self.pixels(bgr.shape[1], bgr.shape[0])
        if w < 4 or h < 4:
            raise ValueError("Область слишком мала. Выделите её заново")
        return bgr[y : y + h, x : x + w]


def signature(crop):
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (120, 40), interpolation=cv2.INTER_AREA)


@dataclass
class Calibration:
    width: int = 0
    height: int = 0
    language: str = "rus"
    map_name: str = ""
    sensitivity: str = ""
    bindings: str = ""
    boxes: dict[str, Box] = field(default_factory=dict)
    templates: dict[str, str] = field(default_factory=dict)

    @property
    def size(self):
        return self.width, self.height

    def bind_size(self, size):
        if self.width and tuple(size) != self.size:
            raise ValueError(
                f"Размер окна изменился. Ожидалось {self.width} × {self.height}, получено {size[0]} × {size[1]}"
            )
        self.width, self.height = map(int, size)

    def assign(self, key: str, rect: Box, frame):
        if key not in LABELS:
            raise ValueError("Неизвестный тип области")
        crop = rect.crop(frame)
        self.bind_size((frame.shape[1], frame.shape[0]))
        if key in SCREENS:
            marker = signature(crop)
            if marker.std() < 7:
                raise ValueError("В выделении мало деталей. Добавьте часть надписи или значка")
            self.templates[key] = base64.b64encode(marker.tobytes()).decode("ascii")
        self.boxes[key] = rect

    def marker(self, key):
        data = base64.b64decode(self.templates[key], validate=True)
        return np.frombuffer(data, np.uint8).reshape((40, 120))

    def remove(self, key):
        self.boxes.pop(key, None)
        self.templates.pop(key, None)

    def missing(self, training=False, snapshots=False):
        if snapshots:
            return [
                k
                for k in ("menu", "level", "xp")
                if k not in self.boxes or k == "menu" and k not in self.templates
            ]
        keys = ("menu", "game", "result") if training else REQUIRED
        missing = [k for k in keys if k not in self.boxes or k in SCREENS and k not in self.templates]
        if not training and any(k.startswith("end_") for k in self.boxes):
            missing.extend(k for k in ("end_level", "end_xp") if k not in self.boxes)
        return missing

    def dumps(self):
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def loads(cls, text):
        raw = json.loads(text)
        raw["boxes"] = {k: Box(**v) for k, v in raw.get("boxes", {}).items() if k in LABELS}
        obj = cls(**raw)
        if obj.language not in ("rus", "eng"):
            raise ValueError("Выберите язык CS2")
        for key in obj.templates:
            if key not in SCREENS:
                raise ValueError("Неизвестная область интерфейса")
            obj.marker(key)
        return obj
