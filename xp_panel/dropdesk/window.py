"""Main window, settings and lifecycle for an observation session."""

import os
import sqlite3
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

from . import __version__
from .calibration_page import CalibrationPage
from .controller import Monitor
from .domain import Limits, Mode, Reading
from .ledger_page import EventsPage, HistoryPage
from .recording_page import RecordingPage
from .session_page import SessionPage
from .storage import Ledger
from .widgets import LIME, MUTE, button, icon, layout, local_date, mark, panel, row, title
from .windows import IS_WINDOWS, EmergencyKey, WindowError, geometry, windows

PAGES = (
    ("Сессия", "monitor-play"),
    ("Калибровка", "scan"),
    ("Маршруты", "route"),
    ("Модель", "brain-circuit"),
    ("История", "history"),
    ("Журнал", "logs"),
)


def spin(minimum, maximum, unit=""):
    w = QSpinBox()
    w.setRange(minimum, maximum)
    w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    w.setAlignment(Qt.AlignmentFlag.AlignRight)
    w.setSuffix(unit)
    w.setKeyboardTracking(False)
    w.setFixedWidth(108)
    return w


class Window(Monitor, QMainWindow):
    def __init__(self, db: Ledger, hotkey: EmergencyKey):
        super().__init__()
        self.db = db
        self.key = hotkey
        self.pid = None
        self.session = self.worker = self.target = self.recording = None
        self.last_analysis = None
        self.inspecting = False
        self.loading = False
        self.setWindowTitle("DropDesk XP  ·  CS2")
        self.setWindowIcon(icon("crosshair", LIME, 48))
        bounds = self.screen().availableGeometry()
        self.resize(min(1340, bounds.width() - 16), min(850, bounds.height() - 40))
        self.setMinimumSize(750, 490)
        self.tray = None
        root = QWidget()
        root.setObjectName("surface")
        root.setMinimumSize(1000, 620)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        main = layout("v", root, space=0)
        head, nav = panel("top", "h", (20, 0, 20, 0), 5)
        head.setFixedHeight(68)
        logo = mark("crosshair", "#141e0e", 24)
        logo.setFixedSize(35, 35)
        logo.setObjectName("logo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav.addLayout(row(logo, title("DropDesk", "brand"), title("XP", "pill"), space=8))
        nav.addSpacing(15)
        self.nav = []
        for i, (name, symbol) in enumerate(PAGES):
            b = button(name, symbol, lambda j=i: self.show_page(j), "nav")
            b.setCheckable(True)
            nav.addWidget(b)
            self.nav.append(b)
        nav.addStretch()
        self.settings_btn = button("", "settings-2", self.settings, "flat", "Настройки")
        nav.addWidget(self.settings_btn)
        main.addWidget(head)
        body = layout("h", space=0)
        main.addLayout(body, 1)
        self.sidebar, left = panel("side", margin=(16, 18, 16, 16), space=10)
        self.sidebar.setFixedWidth(235)
        root.setMinimumHeight(710)
        body.addWidget(self.sidebar)
        left.addLayout(
            row(
                title("ПРОФИЛИ", "kicker"),
                None,
                button("", "pencil", self.rename_profile, "flat", "Переименовать профиль"),
                button("", "plus", self.add_profile, "flat", "Добавить локальный профиль"),
                space=4,
            )
        )
        self.users = QListWidget()
        self.users.setObjectName("profiles")
        self.users.setMinimumHeight(57)
        self.users.setIconSize(QSize(18, 18))
        self.users.currentItemChanged.connect(self.change_profile)
        left.addWidget(self.users, 1)
        self.import_btn = button(
            "Из DropDesk 0.4",
            "download",
            self.import_old,
            "flat",
            "Импортировать список профилей DropDesk 0.4",
        )
        left.addWidget(self.import_btn)
        self.launch_btn = button("Запустить CS2 · DM", "play", self.launch_dm)
        left.addWidget(self.launch_btn)
        self.rank_goal = QCheckBox("До ранга · 5 000 XP")
        self.rank_goal.setToolTip("После первого замера цель равна 5000 минус текущий XP")
        self.rank_goal.toggled.connect(self.rank_changed)
        left.addWidget(self.rank_goal)
        self.fields = []
        for label, limit, suffix, tooltip in (
            ("Цель", 200000, " XP", "Желаемый прирост за сессию"),
            ("Матчи", 200, "", "Максимум матчей за сессию"),
            ("Время", 1440, " мин", "Лимит активного времени"),
        ):
            if not self.fields:
                bar, _ = panel("separator", margin=0)
                bar.setFixedHeight(1)
                left.addWidget(bar)
                left.addSpacing(3)
                left.addWidget(title("ЦЕЛЬ И ЛИМИТЫ", "kicker"))
            field = spin(1, limit, suffix)
            field.setToolTip(tooltip)
            field.setAccessibleName(tooltip)
            field.valueChanged.connect(self.update_limits)
            self.fields.append(field)
            if len(self.fields) == 1:
                self.rank_text = title("До ранга", "good")
                left.addLayout(row(title(label, "body"), None, self.rank_text, field))
            else:
                left.addLayout(row(title(label, "body"), None, field))
        self.goal, self.max_games, self.minutes = self.fields
        left.addSpacing(5)
        card, week = panel("bar", margin=12, space=7)
        week.addLayout(row(mark("gift", LIME, 17), title("Дроп недели", "subtitle"), None))
        self.week_value = title("", "good", True)
        self.week_status = title("", "body", True)
        self.week_time = title("", "muted", True)
        week.addWidget(self.week_value)
        week.addWidget(self.week_status)
        week.addWidget(self.week_time)
        self.reward_btn = button("Отметить дроп", "check", self.reward, "flat")
        week.addWidget(self.reward_btn)
        left.addWidget(card)
        self.version = title(f"v{__version__}   ·   Локально", "muted")
        left.addLayout(row(mark("shield-check", MUTE, 15), self.version, None))
        self.stack = QStackedWidget()
        self.stack.setContentsMargins(21, 19, 21, 19)
        body.addWidget(self.stack, 1)
        self.tracker = SessionPage(self)
        self.cal_page = CalibrationPage(self)
        self.route_page = RecordingPage(self, "route")
        self.model_page = RecordingPage(self, "stage")
        self.history = HistoryPage(self)
        self.log = EventsPage(self)
        self.pages = [self.tracker, self.cal_page, self.route_page, self.model_page, self.history, self.log]
        for page in self.pages:
            self.stack.addWidget(page)
        self.shortcut = QShortcut(QKeySequence("F8"), self)
        self.shortcut.activated.connect(self.stop)
        self.load_profiles(int(self.db.option("active", "1")))
        self.show_page(0)
        self.poller = QTimer(self)
        self.poller.setInterval(40)
        self.poller.timeout.connect(self.poll)
        self.poller.start()
        self.calendar = QTimer(self)
        self.calendar.setInterval(15000)
        self.calendar.timeout.connect(self.refresh_week)
        self.calendar.start()

    def report(self, message):
        box = QMessageBox(QMessageBox.Icon.Information, "DropDesk XP", "", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(str(message)[:1200])
        box.exec()

    def show_page(self, i):
        if self.inspecting and i != 1:
            return
        self.stack.setCurrentIndex(i)
        for j, b in enumerate(self.nav):
            b.setChecked(i == j)
        if i in (4, 5):
            self.pages[i].load()
        if i == 0:
            self.ready()

    def load_profiles(self, target=None):
        self.users.blockSignals(True)
        self.users.clear()
        selected = 0
        for i, user in enumerate(self.db.profiles()):
            item = QListWidgetItem(icon("user-round", MUTE), user["name"])
            item.setData(Qt.ItemDataRole.UserRole, user["id"])
            item.setToolTip(user["name"])
            self.users.addItem(item)
            if user["id"] == target:
                selected = i
        self.users.blockSignals(False)
        self.users.setCurrentRow(selected)

    def change_profile(self, item, *_):
        if not item or self.busy():
            return
        self.pid = item.data(Qt.ItemDataRole.UserRole)
        self.db.set_option("active", self.pid)
        self.session = self.target = self.recording = self.last_analysis = None
        self.tracker.clear()
        p = self.db.profile(self.pid)
        self.loading = True
        self.rank_goal.setChecked(self.db.option(f"rank_{self.pid}", "0") == "1")
        for f, k in zip(self.fields, ("goal", "cap", "minutes")):
            f.setValue(p[k])
        self.loading = False
        self.cal_page.load(self.db.calibration(self.pid))
        self.route_page.load()
        self.model_page.load()
        self.refresh_week()
        self.show_page(self.stack.currentIndex())

    def add_profile(self):
        name, ok = QInputDialog.getText(self, "Новый профиль", "Псевдоним без пароля и данных входа")
        if ok:
            try:
                self.load_profiles(self.db.add_profile(name))
            except (ValueError, sqlite3.IntegrityError):
                self.report("Укажите уникальный псевдоним от 1 до 64 знаков")

    def rename_profile(self):
        name, ok = QInputDialog.getText(
            self, "Профиль", "Псевдоним", text=self.db.profile(self.pid)["name"]
        )
        if ok:
            try:
                self.db.rename(self.pid, name)
                self.users.currentItem().setText(name.strip())
                self.users.currentItem().setToolTip(name.strip())
            except (ValueError, sqlite3.IntegrityError):
                self.report("Укажите уникальный псевдоним от 1 до 64 знаков")

    def import_old(self):
        path = Path(os.environ.get("LOCALAPPDATA", ".")) / "DropDesk" / "state.json"
        if not path.is_file():
            name, _ = QFileDialog.getOpenFileName(
                self, "Выберите state.json из DropDesk 0.4", "", "База DropDesk (state.json)"
            )
            if not name:
                return
            path = Path(name)
        try:
            count = self.db.import_dropdesk(path)
        except (ValueError, AttributeError, OSError) as exc:
            self.report(f"Не удалось импортировать список. {exc}")
            return
        self.load_profiles(self.pid)
        self.report(
            f"Добавлено профилей — {count}. Скопированы только псевдоним и SteamID. База 0.4 не изменена"
        )

    def rank_changed(self, checked):
        if not self.loading and self.pid and not self.busy():
            self.db.set_option(f"rank_{self.pid}", int(checked))
            self.reset_idle()

    def launch_dm(self):
        if self.busy() or not self.first_start():
            return
        from .launcher import launch_deathmatch

        user = self.db.profile(self.pid)
        name = user["name"] + (f" · {user['legacy_id']}" if user["legacy_id"] else "")
        dialog = QMessageBox(self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setWindowTitle("Открыть CS2 через Steam")
        dialog.setText(
            f"Вы вошли в Steam под профилем «{name}»?\n\nЗапуск передаст предпочтение Deathmatch и включит цель до следующего ранга. Проверьте режим в игре и начните матч вручную."
        )
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if dialog.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            if windows():
                self.report("CS2 уже открыта. Проверьте профиль и выберите «Бой насмерть» в меню игры.")
            else:
                launch_deathmatch()
        except (OSError, ImportError, WindowError) as exc:
            self.report(f"Не удалось открыть CS2 через Steam. {exc}")
            return
        self.tracker.mode.setCurrentIndex(0)
        self.rank_goal.setChecked(True)
        self.target = None
        self.reset_idle()
        self.show_page(0)

    def limits(self):
        return Limits(
            5000
            if self.rank_goal.isChecked() and self.mode() in (Mode.OBSERVE, Mode.SNAPSHOTS)
            else self.goal.value(),
            1 if self.snapshots() else self.max_games.value(),
            self.minutes.value(),
        )

    def update_limits(self, *_):
        if not self.loading and self.pid and not self.busy():
            self.db.set_limits(self.pid, Limits(*(f.value() for f in self.fields)))
            self.reset_idle()

    def refresh_week(self):
        self.week = self.db.weekly(self.pid)
        notice = (
            "Набор получен"
            if self.week["claimed"]
            else ("Проверьте набор в CS2" if self.week["promoted"] else "")
        )
        self.week_status.setVisible(bool(notice))
        self.week_status.setText(notice)
        self.week_value.setText(f"+{self.week['xp']:,} XP за неделю".replace(",", " "))
        self.week_time.setText("Смена · " + local_date(self.week["start"] + 604800)[:-3])
        self.reward_btn.setText("Снять отметку" if self.week["claimed"] else "Отметить дроп")

    def notify_user(self, message):
        if self.db.option("notify", "1") != "1" or not self.isVisible():
            return
        if QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages():
            if self.tray is None:
                self.tray = QSystemTrayIcon(self.windowIcon(), self)
                self.tray.setToolTip("DropDesk XP")
                self.tray.show()
            self.tray.showMessage("DropDesk XP", message, QSystemTrayIcon.MessageIcon.Information, 5000)
        else:
            QApplication.beep()

    def reward(self):
        received = not self.week["claimed"]
        question = (
            "Вы уже забрали недельный набор в CS2?"
            if received
            else "Снять местную отметку о получении набора?"
        )
        if QMessageBox.question(self, "Дроп недели", question) == QMessageBox.StandardButton.Yes:
            try:
                self.db.reward(self.pid, self.week["start"], received)
            except ValueError as exc:
                self.report(str(exc))
                return
            self.refresh_week()
            if received:
                profiles = self.db.profiles()
                here = self.users.currentRow()
                for index in list(range(here + 1, len(profiles))) + list(range(here)):
                    if not self.db.weekly(profiles[index]["id"])["claimed"]:
                        self.users.setCurrentRow(index)
                        self.show_page(0)
                        self.report(
                            "Выбран следующий локальный профиль. Смените аккаунт в Steam вручную и проверьте его перед запуском CS2."
                        )
                        break
                else:
                    self.report("На этой неделе все профили отмечены.")

    def settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Настройки учёта")
        dlg.setMinimumWidth(440)
        box = layout("v", dlg, 22, 12)
        box.addWidget(title("Граница учётной недели"))
        weekday = QComboBox()
        weekday.addItems(
            ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
        )
        weekday.setCurrentIndex(int(self.db.option("weekday", "2")))
        hour = spin(0, 23, ":00 UTC")
        hour.setValue(int(self.db.option("hour", "1")))
        box.addLayout(row(weekday, hour))
        box.addWidget(
            title(
                "По умолчанию используется среда, 01:00 UTC. Это местный расчёт. Проверьте срок в CS2.",
                "body",
                True,
            )
        )
        box.addWidget(title("Сверка XP"))
        save = QCheckBox("Сохранять до 50 фрагментов для ручной проверки")
        save.setChecked(self.db.option("crops", "1") == "1")
        box.addWidget(save)
        box.addWidget(
            title(
                "Хранятся только области ранга и XP. Кадры в разделах «Маршруты» и «Модель» сохраняются по вашей команде.",
                "body",
                True,
            )
        )
        alerts = QCheckBox("Уведомлять о замерах, паузах и возможной награде")
        alerts.setChecked(self.db.option("notify", "1") == "1")
        box.addWidget(alerts)
        box.addWidget(
            title(
                "DropDesk XP · " + __version__ + " · Умолчания применяются ко всем профилям", "muted", True
            )
        )
        box.addLayout(
            row(
                None,
                button("Отмена", "x", dlg.reject, "flat"),
                button("Сохранить", "save", dlg.accept, "primary"),
            )
        )
        if dlg.exec():
            for k, v in (
                ("weekday", weekday.currentIndex()),
                ("hour", hour.value()),
                ("crops", int(save.isChecked())),
                ("notify", int(alerts.isChecked())),
            ):
                self.db.set_option(k, v)
            self.refresh_week()
            self.show_page(self.stack.currentIndex())

    def choose_window(self):
        if not IS_WINDOWS:
            self.report("Выбор открытой CS2 доступен в Windows. Здесь можно проверить повтор записи")
            return False
        try:
            choices = windows()
            if not choices:
                self.report(
                    "Не найдено видимое окно cs2.exe. Откройте CS2 в оконном или безрамочном режиме"
                )
                return False
            labels = [f"{w.title}  ·  PID {w.pid}  ·  {w.hwnd}" for w in choices]
            name, ok = QInputDialog.getItem(self, "Источник кадров", "Окно CS2", labels, 0, False)
            if not ok:
                return False
            target = choices[labels.index(name)]
            _, _, w, h = geometry(target, require_focus=False)
            self.target = target
            self.reset_idle()
            self.tracker.source_note.setText(f"CS2 · {w} × {h}")
            return True
        except WindowError as exc:
            self.report(str(exc))
            return False

    def pick_source(self):
        if self.mode() == Mode.REPLAY:
            path, _ = QFileDialog.getOpenFileName(
                self, "Повтор своей записи", "", "Видео (*.mp4 *.mkv *.avi *.mov *.webm)"
            )
            if path:
                self.recording = Path(path)
                self.reset_idle()
        else:
            self.choose_window()

    def pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка PNG или JPEG в порядке воспроизведения")
        if folder:
            self.recording = Path(folder)
            self.reset_idle()

    def review_dialog(self):
        session = self.session
        if session is None or not session.need_review:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Сверка с профилем CS2")
        dlg.setMinimumWidth(450)
        box = layout("v", dlg, 20, 12)
        box.addWidget(title("Проверьте ранг и текущий XP"))
        if session.last:
            box.addWidget(title(f"Прошлый замер · {session.last}", "body"))
        box.addWidget(title(session.events[-1].message, "alert", True))
        if self.fragment:
            pix = QPixmap()
            pix.loadFromData(self.fragment)
            preview = title("")
            preview.setPixmap(pix.scaledToWidth(min(720, pix.width())))
            box.addWidget(preview)
        lvl = spin(1, 40)
        xp = spin(0, 4999)
        if session.last:
            lvl.setValue(session.last.level)
            xp.setValue(session.last.xp)
        box.addLayout(row(title("Ранг", "body"), lvl, title("Текущий XP", "body"), xp, None))
        check = QCheckBox("Сверил значения в профиле CS2")
        box.addWidget(check)
        accept = button("Применить", "check", dlg.accept, "primary")
        accept.setEnabled(False)
        check.toggled.connect(accept.setEnabled)
        box.addLayout(row(None, button("Отмена", "x", dlg.reject, "flat"), accept))
        if dlg.exec() and self.session is session and session.need_review and not self.key.pressed.is_set():
            try:
                session.review(Reading(lvl.value(), xp.value()))
                self.persist()
                if session.active and not session.waiting_for_result:
                    self.activate()
                else:
                    self.anchor = time.monotonic() - session.elapsed
                self.ready()
            except ValueError as exc:
                self.report(str(exc))

    def closeEvent(self, event):
        self.poller.stop()
        self.calendar.stop()
        closing_worker = self.worker
        try:
            self.stop("Панель закрыта")
        finally:
            if self.tray is not None:
                self.tray.hide()
            if closing_worker and closing_worker.thread.is_alive():
                closing_worker.thread.join(timeout=1.0)
            self.key.close()
            event.accept()
