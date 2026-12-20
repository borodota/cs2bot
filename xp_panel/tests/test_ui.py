from queue import Queue
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QFileDialog, QLabel, QPushButton, QSpinBox

from dropdesk import controller, demo, windows
from dropdesk.domain import Mode, Observation, Reading, Stage
from dropdesk.vision import Analysis
from dropdesk.window import Window
from dropdesk.windows import EmergencyKey


class Messages:
    """Inject already classified frames through the production main-thread queue."""

    def __init__(self, *args, **kwargs):
        self.channel = Queue()
        self.still = kwargs.get("still")
        self.cancelled = False
        self.thread = Mock()
        self.thread.is_alive.return_value = False

    def stop(self):
        self.cancelled = True

    def launch(self):
        return self


@pytest.fixture
def desktop(qapp, ledger, monkeypatch):
    ledger.set_option("notify", 0)
    monkeypatch.setattr(controller, "Worker", Messages)
    w = Window(ledger, EmergencyKey())
    w.resize(1200, 780)
    w.report = Mock()
    w.show()
    w.poller.stop()
    w.calendar.stop()
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def feed(w, screen, value=None, count=3):
    key = {Stage.MENU: "menu", Stage.RESULT: "result", Stage.PLAY: "game"}.get(screen, "loading")
    frame = demo.still(key)
    for _ in range(count):
        assert w.worker is not None
        w.worker.channel.put(Analysis(Observation(w.index, screen, value), frame))
        w.anchor -= 0.4
        w.poll()


def example(w):
    w.db.set_option("warning_v1", "accepted")
    w.tracker.test.click()
    assert w.session.active and not w.sidebar.isEnabled()


def test_start_without_consent_or_configuration_never_captures(desktop):
    w = desktop
    assert w.mode() == Mode.OBSERVE and not w.worker and not w.tracker.start.isEnabled()
    warning = []

    def reject():
        dialog = QApplication.activeModalWidget()
        warning.extend(label.text() for label in dialog.findChildren(QLabel))
        dialog.reject()

    QTimer.singleShot(0, reject)
    w.tracker.test.click()
    assert any("4.C" in t and "блокировк" in t for t in warning)
    assert not w.worker and w.session is None and not w.db.option("warning_v1")
    QTimer.singleShot(0, lambda: QApplication.activeModalWidget().accept())
    w.tracker.example.click()
    assert w.session.active and w.db.option("warning_v1") == "accepted"
    w.tracker.stop.click()
    assert w.worker is None


def test_window_f8_conflict_and_resolution_explain_how_to_fix(desktop, monkeypatch):
    w = desktop
    monkeypatch.setattr(controller, "IS_WINDOWS", True)
    w.ready()
    assert "F8" in w.blocker()[0]
    w.key.registered = True
    assert w.blocker()[1] == "Выбрать окно"
    w.target = windows.Window(1, 2, "Fixture")
    assert w.blocker()[1] == "Калибровка"
    w.fix()
    assert w.stack.currentIndex() == 1
    w.cal_page.load(demo.calibration())
    monkeypatch.setattr(windows, "geometry", lambda *a, **kw: (0, 0, 800, 400))
    w.show_page(0)
    assert not w.tracker.start.isEnabled() and "Размер" in w.blocker()[0]
    monkeypatch.setattr(windows, "geometry", lambda *a, **kw: (0, 0, 1120, 570))
    w.ready()
    assert w.tracker.start.isEnabled()


def test_profile_switch_persists_only_own_settings(desktop, qapp):
    w = desktop
    w.goal.setValue(1700)
    w.cal_page.map_name.setText("Моя карта")
    w.cal_page.save()
    pid = w.db.add_profile("Новый профиль")
    w.load_profiles(pid)
    assert w.pid == pid and w.goal.value() == 450 and not w.cal_page.map_name.text()
    w.users.setCurrentRow(0)
    assert w.pid == 1 and w.goal.value() == 1700 and w.cal_page.map_name.text() == "Моя карта"
    for i, b in enumerate(w.nav):
        b.click()
        qapp.processEvents()
        assert w.stack.currentIndex() == i and b.isChecked()
        assert not w.grab().isNull()


def test_focus_loss_and_f8_drop_old_channels(desktop):
    w = desktop
    example(w)
    feed(w, Stage.MENU, Reading(10, 4700))
    old = w.worker
    old.channel.put(windows.InactiveWindow("Фокус потерян"))
    w.poll()
    assert w.session.stage == Stage.PAUSED and old.cancelled
    assert "Фокус" in w.tracker.status.text()
    w.tracker.start.click()
    assert w.session.active and w.worker is not old
    stale = w.worker
    stale.channel.put(Analysis(Observation(4, Stage.PLAY), demo.still("game")))
    w.key.pressed.set()
    w.poll()
    assert stale.cancelled and w.worker is None and "F8" in w.tracker.status.text()
    w.poll()
    assert w.session.stage == Stage.STOPPED and w.session.last == Reading(10, 4700)
    assert w.sidebar.isEnabled() and not w.tracker.stop.isEnabled()


def test_source_stall_releases_worker_and_pauses(desktop):
    w = desktop
    example(w)
    worker = w.worker
    w.heartbeat -= 30
    w.poll()
    assert w.session.stage == Stage.PAUSED and w.worker is None and worker.cancelled
    assert w.db.events(1, True)[0]["problem"] == 1


def test_paused_review_and_local_crop_preference(desktop):
    w = desktop
    w.db.set_option("crops", "0")
    example(w)
    feed(w, Stage.MENU, None, 22)
    assert w.session.need_review and w.fragment and not w.db.review(w.sid)

    def accept_values():
        dlg = QApplication.activeModalWidget()
        level, xp = dlg.findChildren(QSpinBox)
        level.setValue(10)
        xp.setValue(4700)
        dlg.findChild(QCheckBox).setChecked(True)
        next(b for b in dlg.findChildren(QPushButton) if b.text() == "Применить").click()

    QTimer.singleShot(0, accept_values)
    w.tracker.action.click()
    assert w.session.initial == Reading(10, 4700)
    assert w.worker and w.session.stage == Stage.MENU
    w.db.set_option("crops", "1")
    feed(w, Stage.PLAY)
    feed(w, Stage.RESULT)
    review_worker = w.worker
    for _ in range(32):
        if w.session.stage == Stage.PAUSED:
            break
        feed(w, Stage.RESULT, None, 1)
    assert review_worker.cancelled and w.worker is None
    assert w.session.need_review and w.db.review(w.sid) == w.fragment


def test_second_burst_waits_with_no_worker(desktop, monkeypatch):
    w = desktop
    w.db.set_option("warning_v1", "accepted")
    cal = demo.calibration()
    for k in tuple(cal.boxes):
        if k not in ("menu", "xp", "level"):
            cal.remove(k)
    w.db.save_calibration(1, cal)
    w.cal_page.load(cal)
    w.key.registered = True
    monkeypatch.setattr(controller, "IS_WINDOWS", True)
    monkeypatch.setattr(windows, "geometry", lambda *a, **kw: (0, 0, 1120, 570))
    w.target = windows.Window(100, 50, "Fixture")
    w.tracker.mode.setCurrentIndex(w.tracker.mode.findData(Mode.SNAPSHOTS.value))
    assert w.tracker.start.isEnabled() and w.tracker.start.text() == "Первый замер"
    w.tracker.start.click()
    feed(w, Stage.MENU, Reading(10, 4700))
    assert w.session.waiting_for_result and w.worker is None and not w.sidebar.isEnabled()
    assert w.tracker.start.text() == "Второй замер"
    w.tracker.start.click()
    assert w.worker and w.session.stage == Stage.XP
    w.anchor -= 3
    feed(w, Stage.MENU, Reading(11, 180))
    assert w.worker is None and w.session.earned == 480 and w.session.stage == Stage.STOPPED
    assert w.week["promoted"] and w.week["xp"] == 480
    assert w.tracker.values[1].text() == "+480" and w.tracker.values[2].text() == "0"


def test_replay_history_and_log_tables_and_csv(desktop, tmp_path, monkeypatch):
    w = desktop
    example(w)
    feed(w, Stage.MENU, Reading(10, 4700))
    feed(w, Stage.PLAY)
    feed(w, Stage.RESULT)
    w.index += 10
    feed(w, Stage.RESULT, Reading(11, 180))
    assert w.session.earned == 480 and not w.worker and not w.week["xp"]
    w.show_page(4)
    assert w.history.matches.rowCount() == 1 and w.history.sessions.rowCount() == 1
    assert not w.history.exclude_btn.isVisible()
    path = tmp_path / "история.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(path), ""))
    w.history.export()
    data = path.read_text(encoding="utf-8-sig")
    assert "Пример" in data and "480" in data and "Цель достигнута" in data
    w.show_page(5)
    assert w.log.events.rowCount() > 3
    w.log.errors.setChecked(True)
    assert not w.log.events.rowCount()


def test_interactive_selection_relative_to_letterbox(desktop, qapp):
    w = desktop
    w.show_page(1)
    w.cal_page.frame = demo.still("menu")
    w.cal_page.areas.setCurrentRow(2)
    qapp.processEvents()
    canvas = w.cal_page.canvas
    r = canvas.target_rect()
    a = QPoint(round(r.left() + 0.35 * r.width()), round(r.top() + 0.42 * r.height()))
    b = QPoint(round(r.left() + 0.52 * r.width()), round(r.top() + 0.57 * r.height()))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    QTest.mouseMove(canvas, b)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
    box = w.db.calibration(1).boxes["xp"]
    assert abs(box.x - 0.35) < 0.01 and abs(box.y - 0.42) < 0.01
    assert abs(box.w - 0.17) < 0.01 and abs(box.h - 0.15) < 0.01


def test_no_model_does_not_make_predictions(desktop):
    w = desktop
    w.show_page(3)
    w.model_page.frame = demo.still("game")
    w.model_page.predict()
    assert w.model_page.model is None and w.report.called and not w.worker


def test_local_f8_shortcut_stops_example(desktop, qapp):
    w = desktop
    example(w)
    w.activateWindow()
    qapp.processEvents()
    QTest.keyClick(w, Qt.Key.Key_F8)
    qapp.processEvents()
    assert w.session.stage == Stage.STOPPED and w.worker is None


def test_dm_confirmed_launch_and_remaining_to_rank(desktop, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from dropdesk import launcher, window

    w = desktop
    w.db.set_option("warning_v1", "accepted")
    monkeypatch.setattr(window, "windows", lambda: [])
    launch = Mock()
    monkeypatch.setattr(launcher, "launch_deathmatch", launch)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    w.launch_dm()
    launch.assert_not_called()
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
    w.launch_dm()
    launch.assert_called_once()
    assert w.rank_goal.isChecked() and w.limits().goal == 5000
    assert w.worker is None


def test_manual_claim_moves_to_unclaimed_local_profile(desktop, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w = desktop
    skipped = w.db.add_profile("B")
    pending = w.db.add_profile("C")
    w.db.reward(skipped, w.week["start"])
    w.load_profiles(1)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    w.reward()
    assert w.pid == pending and not w.target and not w.worker
    assert w.db.weekly(1)["claimed"] and not w.week["claimed"]
