"""Pure XP accounting. Profile readings never come from the match scoreboard."""

from dataclasses import dataclass
from enum import StrEnum

LEVEL_XP = 5000


class Mode(StrEnum):
    OBSERVE = "Наблюдение"
    SNAPSHOTS = "Два замера"
    REPLAY = "Повтор записи"
    TRAINING = "Тренировка"
    DEMO = "Пример"


class Stage(StrEnum):
    CHECK = "Проверка"
    MENU = "Меню"
    SEARCH = "Поиск"
    ACCEPT = "Подтверждение"
    LOADING = "Загрузка"
    PLAY = "Игра"
    RESPAWN = "Возрождение"
    RESULT = "Итоги"
    XP = "Проверка XP"
    NEXT = "Следующий матч"
    PAUSED = "Пауза"
    STOPPED = "Остановлено"


@dataclass(frozen=True)
class Reading:
    level: int
    xp: int

    def __post_init__(self):
        if type(self.level) is not int or type(self.xp) is not int:
            raise ValueError("Нужны целые значения ранга и XP")
        if not 1 <= self.level <= 40 or not 0 <= self.xp < LEVEL_XP:
            raise ValueError("Ранг от 1 до 40, опыт от 0 до 4 999 XP. Дождитесь конца анимации")

    def __str__(self):
        return f"Ранг {self.level} · {self.xp:,} XP".replace(",", " ")


def difference(before: Reading, after: Reading) -> int:
    if after.level == before.level:
        if after.xp >= before.xp:
            return after.xp - before.xp
        raise ValueError("XP уменьшился без смены ранга")
    if after.level == before.level + 1:
        return LEVEL_XP - before.xp + after.xp
    raise ValueError("Ранг изменился неоднозначно. Сверьте оба замера с профилем")


@dataclass(frozen=True)
class Limits:
    goal: int = 450
    matches: int = 10
    minutes: int = 90

    def __post_init__(self):
        for value, maximum in ((self.goal, 200_000), (self.matches, 200), (self.minutes, 1440)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError("Проверьте цель XP и лимиты сессии")


@dataclass(frozen=True)
class Observation:
    seq: int
    screen: Stage | None
    reading: Reading | None = None


@dataclass(frozen=True)
class Match:
    number: int
    before: Reading | None
    after: Reading | None
    gain: int
    elapsed: int
    manual: bool = False

    @property
    def promoted(self) -> bool:
        return bool(self.before and self.after and self.after.level > self.before.level)


@dataclass(frozen=True)
class Event:
    elapsed: int
    stage: Stage
    message: str
    problem: bool = False
