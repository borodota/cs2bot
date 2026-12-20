"""Main-thread coordinator. Only this object consumes the active worker's messages."""

import sqlite3
import time
from queue import Empty

from PySide6.QtWidgets import QDialog

from . import demo
from .calibration import LABELS
from .capture import INTERVAL
from .domain import Limits, Mode, Stage
from .session import Session
from .vision import review_image
from .widgets import button, layout, row, title
from .windows import IS_WINDOWS
from .worker import Source, Worker


class Monitor:
    def mode(self):
        return Mode(self.tracker.mode.currentData())

    def training(self):
        return self.mode() == Mode.TRAINING

    def snapshots(self):
        return self.mode() == Mode.SNAPSHOTS

    def missing_areas(self):
        return self.cal_page.cal.missing(self.training(), self.snapshots())

    def busy(self):
        return self.inspecting or self.session is not None and self.session.stage != Stage.STOPPED

    def reset_idle(self):
        if not self.busy():
            self.session = None
            self.last_analysis = None
            self.tracker.clear()
            self.ready()

    def mode_changed(self, *_):
        self.reset_idle()

    def blocker(self):
        if self.mode() == Mode.REPLAY:
            if not self.recording:
                return (
                    "Выберите видео или папку с последовательными кадрами",
                    "Открыть запись",
                    self.pick_source,
                )
        else:
            if not IS_WINDOWS:
                return (
                    "Наблюдение работает в Windows. Здесь доступен повтор записи",
                    "Открыть пример",
                    self.example,
                )
            if not self.key.registered:
                return (
                    "Windows не выделила глобальную F8. Освободите клавишу и перезапустите панель",
                    "Подробнее",
                    self.hotkey_help,
                )
            if not self.target:
                return (
                    "Нужно выбрать открытое окно CS2 и настроить области",
                    "Выбрать окно",
                    self.pick_source,
                )
        missing = self.missing_areas()
        if missing:
            return (
                "Укажите области — " + ", ".join(LABELS[k] for k in missing),
                "Калибровка",
                lambda: self.show_page(1),
            )
        if self.mode() != Mode.REPLAY:
            from .windows import WindowError, geometry

            try:
                _, _, w, h = geometry(self.target, require_focus=False)
                if self.cal_page.cal.size != (w, h):
                    return (
                        "Размер окна отличается от калибровки. Верните прежний размер или сбросьте области",
                        "Калибровка",
                        lambda: self.show_page(1),
                    )
            except WindowError as exc:
                return str(exc), "Выбрать окно", self.pick_source
        return None

    def hotkey_help(self):
        self.report(
            "Регистрация F8 не удалась. Проверьте сочетания клавиш в других программах. Воспроизведение файлов доступно отдельно"
        )

    def fix(self):
        if self.busy():
            if self.session and self.session.need_review:
                self.review_dialog()
            return
        blocker = self.blocker()
        if blocker:
            blocker[2]()
        elif self.session:
            self.show_page(4)

    def ready(self):
        if self.pid is None:
            return
        t = self.tracker
        s = self.session
        busy = self.busy()
        active = bool(s and s.active)
        paused = bool(s and s.stage == Stage.PAUSED)
        waiting = bool(s and s.waiting_for_result)
        self.sidebar.setEnabled(not busy)
        self.settings_btn.setEnabled(not busy)
        for i, b in enumerate(self.nav):
            b.setEnabled(not self.inspecting and (not busy or i in (0, 4, 5)))
        self.cal_page.setEnabled(not self.inspecting)
        rank_mode = self.mode() in (Mode.OBSERVE, Mode.SNAPSHOTS)
        self.rank_goal.setEnabled(rank_mode)
        self.rank_text.setVisible(rank_mode and self.rank_goal.isChecked())
        self.goal.setVisible(not (rank_mode and self.rank_goal.isChecked()))
        self.goal.setEnabled(not self.training())
        self.max_games.setEnabled(not self.snapshots())
        self.cal_page.requirement.setText(
            "Нужны первые 3 области"
            if self.snapshots()
            else "Меню, игра и итоги"
            if self.training()
            else "Первые 5 нужны для учёта XP"
        )
        for control in (t.mode, t.source_btn, t.folder_btn, t.example, t.setup, t.test):
            control.setEnabled(not busy)
        replay = self.mode() == Mode.REPLAY
        t.folder_btn.setVisible(replay)
        t.source_btn.setText("Видео" if replay else "Выбрать окно")
        t.source_note.setText(
            (self.recording.name if self.recording else "Запись не выбрана")
            if replay
            else f"CS2 · PID {self.target.pid}"
            if self.target
            else "Окно не выбрано"
        )
        t.source_note.setToolTip(t.source_note.text())
        block = None if busy else self.blocker()
        t.start.setEnabled(waiting or paused or not busy and not block)
        t.start.setToolTip(block[0] if block else "")
        t.start.setText(
            "Второй замер"
            if waiting
            else "Продолжить"
            if paused
            else "Первый замер"
            if self.snapshots() and not busy
            else "Старт"
        )
        t.pause.setEnabled(active)
        t.after.setEnabled(active and s.mode != Mode.SNAPSHOTS and not s.finish_after)
        t.after.setText("До конца матча" if active and s.finish_after else "Завершить после матча")
        t.stop.setEnabled(busy)
        t.update_metrics(s, self.limits())
        t.action.hide()
        t.action.setToolTip("")
        if s:
            message = s.events[-1].message
            if s.mode == Mode.DEMO:
                message = "Пример · " + message
            if s.need_review:
                t.action.setText("Сверить XP")
                t.action.show()
            elif not busy:
                t.action.setText(block[1] if block else "История")
                t.action.show()
                if block:
                    t.action.setToolTip(block[0])
                if s.matches and s.earned:
                    last = s.matches[-1]
                    message += f" · {last.before} → {last.after} · +{last.gain} XP"
            t.status.setText(message)
        elif block:
            t.status.setText(block[0])
            t.action.setText(block[1])
            t.action.show()
        else:
            t.status.setText(
                "Можно начать. После старта переключитесь в CS2"
                if not replay
                else "Запись готова к проверке. Она не изменит недельную сумму"
            )
        t.status.setToolTip(t.status.text())
        if not busy and t.canvas.image is None:
            t.canvas.hint = ""
            t.empty.show()
            t.setup.setVisible(bool(self.missing_areas()))
            t.hero.setText(
                "Выберите запись"
                if replay and not self.recording
                else "Подключите окно CS2"
                if not replay and not self.target
                else "Настройте области"
                if block
                else "Можно начинать"
            )
            t.instruction.setText(
                "Откройте запись и выделите области на своих кадрах."
                if replay
                else "Покажите ранг и XP до и после одного матча. Между замерами захват выключен."
                if self.snapshots()
                else "Откройте меню CS2 и укажите области ранга и XP."
                if block
                else "Проверьте, что в CS2 открыт выбранный профиль."
            )
        self.refresh_week()

    def first_start(self):
        if self.db.option("warning_v1") == "accepted":
            return True
        dlg = QDialog(self)
        dlg.setWindowTitle("Перед первым стартом")
        dlg.setMinimumWidth(495)
        box = layout("v", dlg, 23, 14)
        box.addWidget(title("Правила Steam и безопасность"))
        box.addWidget(
            title(
                "Раздел 4.C соглашения подписчика Steam запрещает автоматизацию игрового прогресса и получение наград без участия игрока. По разделу 4.D возможна блокировка аккаунта.",
                "alert",
                True,
            )
        )
        box.addWidget(
            title(
                "DropDesk XP наблюдает за видимым окном или читает запись. Подбор, игра и получение предметов остаются за вами. Программа не гарантирует начисление XP или отсутствие санкций.",
                "body",
                True,
            )
        )
        box.addWidget(
            title(
                "Перед стартом проверьте профиль и закройте личные уведомления. При ошибке распознавания могут сохраниться фрагменты с рангом и XP. Это можно выключить в настройках.",
                "body",
                True,
            )
        )
        link = title("")
        from PySide6.QtCore import Qt

        link.setTextFormat(Qt.TextFormat.RichText)
        link.setText(
            '<a style="color:#bafa63" href="https://store.steampowered.com/subscriber_agreement/?l=russian#4">Открыть раздел 4 соглашения Steam</a>'
        )
        link.setOpenExternalLinks(True)
        box.addWidget(link)
        box.addLayout(
            row(
                None,
                button("Отмена", "x", dlg.reject, "flat"),
                button("Понятно", "check", dlg.accept, "primary"),
            )
        )
        if not dlg.exec():
            return False
        self.db.set_option("warning_v1", "accepted")
        return True

    def example(self):
        if not self.busy() and self.first_start():
            self.begin(Source(Mode.DEMO), demo.calibration(), Limits())

    def start(self):
        if self.session and self.session.waiting_for_result:
            self.session.tick(time.monotonic() - self.anchor)
            self.session.measure_result()
            self.persist()
            if self.session.active:
                self.activate()
            return
        if self.session and self.session.stage == Stage.PAUSED:
            self.anchor = time.monotonic() - self.session.elapsed
            self.session.resume()
            self.persist()
            if self.session.active and not self.session.waiting_for_result:
                self.activate()
            self.ready()
            return
        if self.busy():
            return
        if blocker := self.blocker():
            self.report(blocker[0])
            return
        if not self.first_start():
            return
        cal = self.db.calibration(self.pid)
        if self.snapshots():
            for name in tuple(cal.boxes):
                if name not in ("menu", "xp", "level", "left", "bar"):
                    cal.remove(name)
        self.begin(Source(self.mode(), self.target, self.recording), cal, self.limits())

    def begin(self, source, calibration, limits):
        self.source = source
        self.active_cal = calibration
        self.last_analysis = None
        self.fragment = None
        self.index = 0
        self.session = Session(source.mode, limits, until_rank=self.rank_goal.isChecked())
        self.sid = self.db.begin(self.pid, self.session, calibration.map_name)
        self.saved = len(self.session.events)
        self.tracker.clear()
        self.activate()
        self.ready()

    def activate(self):
        self.stop_worker()
        self.anchor = time.monotonic() - self.session.elapsed
        self.heartbeat = time.monotonic()
        self.first_frame = True
        self.worker = Worker(self.source, self.active_cal, self.key.pressed, self.index).launch()
        self.tracker.empty.hide()
        self.tracker.state_badge.setText("Переключитесь в CS2" if self.source.live else "Читаю запись")
        if self.source.live:
            self.tracker.canvas.hint = "Переключитесь в CS2 в течение 14 секунд"
        else:
            self.tracker.canvas.hint = "Подготовка кадров"
        self.tracker.canvas.update()

    def inspect(self, frame, diagnostic):
        if self.busy():
            return
        if frame is None:
            if not self.target and not self.choose_window():
                return
            if not self.key.registered:
                self.hotkey_help()
                return
        self.cal_page.save()
        self.inspecting = True
        self.diagnostic = diagnostic
        self.heartbeat = time.monotonic()
        self.first_frame = True
        self.worker = Worker(
            Source(Mode.OBSERVE, self.target),
            self.cal_page.cal,
            self.key.pressed,
            diagnostic=diagnostic,
            still=frame,
            snapshot=True,
        ).launch()
        self.cal_page.note.setText(
            "Переключитесь в CS2. Снимок через 3 с после переключения. F8 отменяет захват"
            if frame is None
            else "Проверяю разметку…"
        )
        self.ready()

    def stop_worker(self):
        if self.worker:
            self.worker.stop()
            self.worker = None

    def persist(self):
        s = self.session
        if not s or len(s.events) == self.saved:
            return
        self.fragment = None
        if s.need_review and self.last_analysis is not None:
            self.fragment = review_image(self.last_analysis, self.active_cal)
        try:
            self.db.save(self.sid, s, self.fragment if self.db.option("crops", "1") == "1" else None)
        except sqlite3.Error as exc:
            self.stop_worker()
            s.stop("Не удалось сохранить результат", error=True)
            self.saved = len(s.events)
            self.ready()
            self.report(f"Не удалось сохранить данные. Наблюдение остановлено. {exc}")
            return
        new_events = s.events[self.saved :]
        self.saved = len(s.events)
        if not s.active or s.waiting_for_result:
            self.stop_worker()
        self.ready()
        if self.source.live:
            if (
                any("еженедельный набор" in event.message for event in new_events)
                and not self.week["claimed"]
            ):
                self.notify_user("Ранг повышен. Проверьте недельный набор в CS2")
            elif s.waiting_for_result or s.stage == Stage.PAUSED or s.stage == Stage.STOPPED:
                self.notify_user(s.events[-1].message)
            elif s.stage == Stage.MENU and s.initial and s.initial == s.last and not s.matches:
                self.notify_user(f"Стартовый замер · {s.initial}. Можно начать матч")
        if self.stack.currentIndex() in (4, 5):
            self.stack.currentWidget().load()

    def pause(self):
        if self.session and self.session.active:
            self.stop_worker()
            self.session.pause()
            self.persist()

    def finish_after(self):
        if self.session and self.session.active:
            self.session.request_finish()
            self.persist()

    def stop(self, reason="Остановлено пользователем", *, error=False):
        self.stop_worker()
        if self.inspecting:
            self.inspecting = False
            self.cal_page.note.setText(reason)
            self.ready()
        if self.session and self.session.stage != Stage.STOPPED:
            self.session.stop(reason, error=error)
            self.persist()

    def interrupted(self, reason):
        self.stop_worker()
        if self.inspecting:
            self.inspecting = False
            self.cal_page.note.setText(reason)
            self.ready()
        elif self.session and self.session.active:
            self.session.pause(reason, error=True)
            self.persist()

    def poll(self):
        if self.key.pressed.is_set():
            self.stop("Остановлено клавишей F8")
            self.key.pressed.clear()
            return
        worker = self.worker
        if (
            IS_WINDOWS
            and (
                (self.inspecting and worker and worker.still is None)
                or (self.session and self.session.active and self.source.live)
            )
            and not self.key.registered
        ):
            self.stop("Глобальная клавиша F8 недоступна. Перезапустите панель", error=True)
            return
        if worker is None:
            if self.session and self.session.waiting_for_result:
                self.session.tick(time.monotonic() - self.anchor)
                self.persist()
                self.tracker.update_metrics(self.session, self.session.limits)
            return
        now = time.monotonic()
        if now - self.heartbeat > (25.0 if self.first_frame else 6.0):
            self.interrupted("Нет новых кадров. Проверьте захват и нажмите «Продолжить»")
            return
        if not self.inspecting and self.source.live:
            self.session.tick(now - self.anchor)
            self.persist()
            if not self.session.active:
                return
            self.tracker.update_metrics(self.session, self.session.limits)
        try:
            packet = worker.channel.get_nowait()
        except Empty:
            return
        if worker is not self.worker or self.key.pressed.is_set():
            return
        self.heartbeat = now
        self.first_frame = False
        if isinstance(packet, Exception):
            message = str(packet).strip() or type(packet).__name__
            self.interrupted(message[:360])
        elif packet is None:
            self.stop("Запись закончилась")
        elif self.inspecting:
            self.stop_worker()
            self.inspecting = False
            self.cal_page.show_analysis(packet, self.diagnostic)
            if worker.still is None:
                self.notify_user("Снимок готов. Вернитесь к калибровке")
            self.ready()
        else:
            self.last_analysis = packet
            self.index = packet.evidence.seq + 1
            elapsed = now - self.anchor if self.source.live else packet.evidence.seq * INTERVAL
            self.session.feed(packet.evidence, elapsed)
            self.tracker.show_frame(packet, self.active_cal)
            self.persist()
            self.tracker.update_metrics(self.session, self.session.limits)
