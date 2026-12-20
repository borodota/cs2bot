"""Deterministic observer. Its output consists only of events and measurements."""

from .domain import Event, Limits, Match, Mode, Observation, Reading, Stage, difference

# Time limits for lack of progress, in seconds. No stage sends a game command.
TIMEOUT = {
    Stage.CHECK: 45,
    Stage.MENU: 600,
    Stage.SEARCH: 360,
    Stage.ACCEPT: 60,
    Stage.LOADING: 180,
    Stage.PLAY: 1500,
    Stage.RESPAWN: 90,
    Stage.RESULT: 45,
    Stage.XP: 50,
    Stage.NEXT: 600,
}

HINT = {
    Stage.CHECK: "Покажите свой ранг и текущий XP в меню CS2",
    Stage.MENU: "Начальный замер сохранён. Начните матч в CS2",
    Stage.SEARCH: "Ожидаю подключения к матчу",
    Stage.ACCEPT: "Подтвердите матч в CS2",
    Stage.LOADING: "Ожидаю появления игрового интерфейса",
    Stage.PLAY: "Слежу за окончанием матча",
    Stage.RESPAWN: "Ожидаю возврата в игру",
    Stage.RESULT: "Дожидаюсь конца анимации начисления",
    Stage.XP: "Покажите ранг и XP профиля после матча",
    Stage.NEXT: "Результат сохранён. Можно начать следующий матч вручную",
}

# Missing optional markers may be skipped. A result always requires a
# previously observed game. A new menu cannot impersonate a result screen.
ALLOWED = {
    Stage.CHECK: {Stage.MENU},
    Stage.MENU: {Stage.SEARCH, Stage.ACCEPT, Stage.LOADING, Stage.PLAY},
    Stage.SEARCH: {Stage.MENU, Stage.ACCEPT, Stage.LOADING, Stage.PLAY},
    Stage.ACCEPT: {Stage.MENU, Stage.SEARCH, Stage.LOADING, Stage.PLAY},
    Stage.LOADING: {Stage.MENU, Stage.PLAY},
    Stage.PLAY: {Stage.RESPAWN, Stage.RESULT},
    Stage.RESPAWN: {Stage.PLAY, Stage.RESULT},
    Stage.NEXT: {Stage.MENU, Stage.SEARCH, Stage.ACCEPT, Stage.LOADING, Stage.PLAY},
}


class Session:
    FRAMES = 3
    ANIMATION = 2.0
    NO_GAIN_DELAY = 6.0
    UNKNOWN_LIMIT = 7.0

    def __init__(self, mode: Mode, limits: Limits, *, until_rank=False):
        self.mode = mode
        self.limits = limits
        self.until_rank = until_rank and mode in (Mode.OBSERVE, Mode.SNAPSHOTS)
        self.stage = Stage.CHECK
        self.resume_stage = Stage.CHECK
        self.initial: Reading | None = None
        self.last: Reading | None = None
        self.last_manual = False
        self.matches: list[Match] = []
        self.events: list[Event] = []
        self.elapsed = 0.0
        self.entered = 0.0
        self.result_at = 0.0
        self.last_seq = -1
        self.finish_after = False
        self.need_review = False
        self._reset_evidence()
        self._log(HINT[Stage.CHECK] if mode != Mode.TRAINING else "Ожидаю меню тренировки")

    def _reset_evidence(self):
        self._candidate = None
        self._screen_count = 0
        self._reading = None
        self._reading_count = 0
        self._unknown_since = None

    @property
    def active(self):
        return self.stage not in (Stage.STOPPED, Stage.PAUSED)

    @property
    def earned(self):
        return sum(m.gain for m in self.matches)

    @property
    def remaining(self):
        return max(0, self.limits.goal - self.earned)

    @property
    def in_match(self):
        return self.stage in (Stage.PLAY, Stage.RESPAWN, Stage.RESULT, Stage.XP)

    @property
    def waiting_for_result(self):
        return self.mode == Mode.SNAPSHOTS and self.stage == Stage.MENU

    def measure_result(self):
        """Only a deliberate request can start the second burst of screenshots."""
        if not self.waiting_for_result:
            return
        if reason := self._limit():
            self.stop(reason)
            return
        self.result_at = self.elapsed
        self._enter(Stage.XP, "Откройте те же ранг и XP после матча")

    def _log(self, message, problem=False):
        self.events.append(Event(int(self.elapsed), self.stage, message, problem))

    def _enter(self, stage, message="", problem=False):
        self.stage = stage
        self.entered = self.elapsed
        self._reset_evidence()
        self._log(message or HINT[stage], problem)

    def pause(self, reason="Пауза по запросу", *, review=False, error=False):
        if self.active:
            self.resume_stage = self.stage
            self.need_review = review
            self._enter(Stage.PAUSED, reason, error or review)

    def resume(self):
        if self.stage != Stage.PAUSED:
            return
        self.need_review = False
        message = HINT[self.resume_stage]
        if self.mode == Mode.SNAPSHOTS and self.resume_stage == Stage.MENU:
            message = "После матча нажмите «Второй замер»"
        self._enter(self.resume_stage, "Наблюдение продолжено. " + message)
        self.tick(self.elapsed)

    def stop(self, reason="Остановлено пользователем", *, error=False):
        if self.stage != Stage.STOPPED:
            self.need_review = False
            self._enter(Stage.STOPPED, reason, error)

    def request_finish(self):
        if self.active:
            self.finish_after = True
            if self.in_match:
                self._log("Завершу сессию после проверки этого матча")
            else:
                self.stop("Активного матча нет. Сессия завершена")

    def _limit(self):
        if self.mode != Mode.TRAINING and self.remaining == 0:
            return "Цель достигнута"
        if len(self.matches) >= self.limits.matches:
            return "Достигнут лимит матчей"
        if self.elapsed >= self.limits.minutes * 60:
            return "Время сессии истекло"
        if self.finish_after:
            return "Завершено после матча"
        return ""

    def tick(self, elapsed: float):
        if not self.active:
            return
        self.elapsed = max(self.elapsed, elapsed)
        reason = self._limit()
        if reason and not self.in_match:
            self.stop(reason)
            return
        if self.waiting_for_result:
            return
        if self.elapsed >= self.limits.minutes * 60 and not self.finish_after:
            self.request_finish()
        if self.stage == Stage.RESULT and self.elapsed - self.result_at >= self.ANIMATION:
            if self.mode == Mode.TRAINING:
                self._record(None, False)
            else:
                self._enter(Stage.XP)
        elif self.elapsed - self.entered >= TIMEOUT[self.stage]:
            review = self.stage in (Stage.CHECK, Stage.XP) and self.mode != Mode.TRAINING
            self.pause(
                f"Истекло время этапа «{self.stage.value}». Проверьте разметку и окно",
                review=review,
                error=True,
            )

    def _record(self, reading, manual):
        # The only result-producing edge. Leaving XP/RESULT disarms it even
        # if the source keeps repeating the same frames with new sequence IDs.
        before = self.last
        if self.mode == Mode.TRAINING:
            gain = 0
        else:
            if before is None or reading is None:
                raise ValueError("Нет двух подтверждённых замеров")
            gain = difference(before, reading)
        match = Match(
            len(self.matches) + 1, before, reading, gain, int(self.elapsed), manual or self.last_manual
        )
        self.matches.append(match)
        self.last = reading
        self.last_manual = manual
        if self.mode != Mode.TRAINING:
            self._log(f"Матч {match.number} · {before} → {reading} · +{gain} XP")
            if match.promoted:
                self._log("Ранг повышен. В CS2 может быть доступен еженедельный набор")
            if not gain:
                self.stop(f"Нет прироста. {before} → {reading}", error=True)
                return
        else:
            self._log(f"Тренировка {match.number} · без профильного XP")
        if reason := self._limit():
            self.stop(reason)
        elif self.mode == Mode.SNAPSHOTS:
            self.stop("Оба замера сохранены")
        else:
            self._enter(Stage.NEXT)

    def _confirm(self, value: Reading, manual=False):
        if self.stage == Stage.CHECK:
            self.initial = self.last = value
            if self.until_rank:
                from .domain import LEVEL_XP

                self.limits = Limits(LEVEL_XP - value.xp, self.limits.matches, self.limits.minutes)
                self._log(f"До следующего ранга осталось {self.limits.goal} XP")
            self.last_manual = manual
            self._log(f"Стартовый замер · {value}")
            if self.mode == Mode.SNAPSHOTS:
                self._enter(
                    Stage.MENU,
                    f"Первый замер · {value}. Захват выключен. После матча нажмите «Второй замер»",
                )
            else:
                self._enter(Stage.MENU)
        elif self.stage == Stage.XP:
            self._record(value, manual)

    def review(self, value: Reading):
        if self.stage != Stage.PAUSED or not self.need_review:
            raise ValueError("Сейчас ручная сверка не требуется")
        if self.resume_stage == Stage.XP:
            difference(self.last, value)
        self.resume()
        if self.active:
            self._confirm(value, manual=True)

    def _unclear(self, message):
        if self._unknown_since is None:
            self._unknown_since = self.elapsed
        elif self.elapsed - self._unknown_since >= self.UNKNOWN_LIMIT:
            review = self.stage in (Stage.CHECK, Stage.XP) and self.mode != Mode.TRAINING
            self.pause(message, review=review, error=True)

    def feed(self, obs: Observation, elapsed: float):
        self.tick(elapsed)
        if not self.active or self.waiting_for_result or obs.seq <= self.last_seq:
            return
        self.last_seq = obs.seq
        screen = obs.screen
        if self._candidate != screen:
            self._candidate = screen
            self._screen_count = 0
            self._reading_count = 0
        self._screen_count += 1
        if self.stage == Stage.RESULT:
            return
        if self.stage in (Stage.CHECK, Stage.XP):
            profile_only = self.stage == Stage.CHECK or self.mode == Mode.SNAPSHOTS
            allowed = (Stage.MENU,) if profile_only else (Stage.RESULT, Stage.MENU)
            if screen not in allowed:
                self._reading_count = 0
                self._unclear("Не вижу экран профиля. Откройте меню или сверьте показания")
                return
            if self.mode == Mode.TRAINING:
                self._unknown_since = None
                if self._screen_count >= self.FRAMES:
                    self._enter(Stage.MENU, "Тренировка. Опыт профиля не учитывается")
                return
            value = obs.reading
            if self.stage == Stage.XP and self.elapsed - self.result_at < self.ANIMATION:
                return
            if value is None:
                self._reading_count = 0
                self._unclear("Не удалось прочитать ранг и XP. Проверьте фрагмент вручную")
                return
            self._unknown_since = None
            self._reading_count = self._reading_count + 1 if value == self._reading else 1
            self._reading = value
            if min(self._screen_count, self._reading_count) < self.FRAMES:
                return
            if (
                self.stage == Stage.XP
                and self.last == value
                and self.elapsed - self.result_at < self.NO_GAIN_DELAY
            ):
                return
            try:
                self._confirm(value)
            except ValueError as exc:
                self.pause(f"{exc}. {self.last} → {value}", review=True)
            return
        if screen == self.stage or (self.stage == Stage.NEXT and screen == Stage.RESULT):
            self._unknown_since = None
            return
        if screen not in ALLOWED.get(self.stage, set()):
            self._unclear("Экран не распознан или пропущены итоги. Проверьте окно и калибровку")
            return
        self._unknown_since = None
        if self._screen_count >= self.FRAMES:
            if screen == Stage.RESULT:
                self.result_at = self.elapsed
            self._enter(screen)
