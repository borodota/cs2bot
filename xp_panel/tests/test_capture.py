from threading import Event

import numpy as np
import pytest

from dropdesk import capture, demo, windows, worker
from dropdesk.calibration import Calibration
from dropdesk.domain import Mode, Reading, Stage
from dropdesk.vision import Analysis
from dropdesk.windows import InactiveWindow, Window, WindowError
from dropdesk.worker import Source, Worker


class FakeScreen:
    monitors = [{"left": -2000, "top": 0, "width": 4000, "height": 1200}]
    closed = False

    def grab(self, rect):
        self.rect = rect
        data = np.zeros((rect["height"], rect["width"], 4), np.uint8)
        data[5:40, 5:40, :3] = 150
        return data

    def close(self):
        self.closed = True


def test_window_identity_rechecked_before_and_after_frame(monkeypatch):
    screen = FakeScreen()
    monkeypatch.setattr(capture.mss, "mss", lambda: screen)
    rect = (-1200, 12, 900, 500)
    target = Window(77, 222, "Fixture")
    monkeypatch.setattr(capture, "geometry", lambda t: rect)
    live = capture.LiveCapture(target)
    assert live.grab().shape == (500, 900, 3)
    assert screen.rect == dict(left=-1200, top=12, width=900, height=500)
    rects = iter([rect, (-1000, 12, 900, 500)])
    monkeypatch.setattr(capture, "geometry", lambda t: next(rects))
    with pytest.raises(WindowError, match="переместилось"):
        live.grab()
    monkeypatch.setattr(capture, "geometry", lambda t: (1500, 12, 900, 500))
    with pytest.raises(WindowError, match="вне рабочего стола"):
        live.grab()
    monkeypatch.setattr(capture, "geometry", lambda t: rect)
    screen.grab = lambda rect: np.zeros((500, 900, 4), np.uint8)
    with pytest.raises(WindowError, match="Пустой"):
        live.grab()
    live.close()
    assert screen.closed


@pytest.mark.parametrize(
    "kind", ["closed", "reused_pid", "changed_exe", "hung", "lost_focus", "minimized", "hidden"]
)
def test_window_geometry_fails_closed(monkeypatch, kind):
    target = Window(901, 108, "Sample")
    for name, value in {
        "IS_WINDOWS": True,
        "is_window": lambda h: kind != "closed",
        "_pid": lambda h: 109 if kind == "reused_pid" else 108,
        "_exe": lambda pid: "other.exe" if kind == "changed_exe" else "cs2.exe",
        "hung": lambda h: kind == "hung",
        "minimized": lambda h: kind == "minimized",
        "visible": lambda h: kind != "hidden",
        "get_focus": lambda: 888 if kind == "lost_focus" else 901,
    }.items():
        monkeypatch.setattr(windows, name, value, raising=False)
    with pytest.raises(InactiveWindow if kind in ("lost_focus", "hidden", "minimized") else WindowError):
        windows.geometry(target)


def test_same_image_freezes_only_after_deadline():
    guard = capture.FrameGuard(seconds=12)
    menu = demo.still("menu")
    guard.check(menu, 1)
    guard.check(menu.copy(), 12.99)
    with pytest.raises(WindowError, match="не меняется"):
        guard.check(menu, 13)
    guard.check(demo.still("game"), 14)
    guard.check(demo.still("game"), 20)


def test_f8_separate_listener_and_cleanup(monkeypatch):
    # Isolated listener fixture. No event is sent to an application or to Windows.
    events = [0, 0x4352]
    unregister = []
    monkeypatch.setattr(windows, "IS_WINDOWS", True)
    monkeypatch.setattr(windows, "create_receiver", lambda *a: 222 if a[8] == -3 else 0, raising=False)
    monkeypatch.setattr(windows, "destroy_receiver", lambda h: unregister.append(h), raising=False)
    monkeypatch.setattr(
        windows,
        "register_key",
        lambda h, k, m, v: (h, k, m, v) == (222, 0x4352, 0x4000, 0x77),
        raising=False,
    )

    def read_message(ptr, *_):
        if not events:
            return False
        ptr._obj.wParam = events.pop(0)
        return True

    monkeypatch.setattr(windows, "peek_message", read_message, raising=False)
    monkeypatch.setattr(windows, "unregister_key", lambda h, k: unregister.append(k), raising=False)
    key = windows.EmergencyKey()
    key.start()
    try:
        assert key.registered and key.pressed.wait(2)
    finally:
        key.close()
    assert not key.registered and unregister == [0x4352, 222]


def test_busy_f8_is_not_reported_as_registered(monkeypatch):
    monkeypatch.setattr(windows, "IS_WINDOWS", True)
    monkeypatch.setattr(windows, "create_receiver", lambda *a: 222, raising=False)
    monkeypatch.setattr(windows, "destroy_receiver", lambda *a: None, raising=False)
    monkeypatch.setattr(windows, "register_key", lambda *a: False, raising=False)
    key = windows.EmergencyKey()
    key.start()
    key.close()
    assert not key.registered


def test_f8_during_pending_capture_discards_result_and_closes(monkeypatch):
    entered, go, closed, emergency = Event(), Event(), Event(), Event()

    class Capture:
        def __init__(self, target):
            pass

        def grab(self):
            entered.set()
            go.wait(3)
            return demo.still("menu")

        def close(self):
            closed.set()

    cal = demo.calibration()
    monkeypatch.setattr(worker, "LiveCapture", Capture)
    w = Worker(Source(Mode.OBSERVE, Window(1, 2, "test")), cal, emergency).launch()
    assert entered.wait(3)
    emergency.set()
    go.set()
    assert closed.wait(3)
    w.thread.join(1)
    assert w.channel.empty() and not w.thread.is_alive()


def test_calibration_single_frame_is_read_only_even_without_ocr(monkeypatch):
    frame = demo.still("menu")
    cal = Calibration()
    monkeypatch.setattr(worker, "Recognizer", lambda *a: pytest.fail("Unexpected OCR"))
    w = Worker(Source(Mode.OBSERVE), cal, Event(), snapshot=True, still=frame).launch()
    packet = w.channel.get(timeout=3)
    w.thread.join(2)
    assert isinstance(packet, Analysis)
    assert packet.frame is frame and packet.evidence.reading is None
    assert w.calibration.size == (1120, 570) and cal.width == 0
    assert not w.thread.is_alive()


def test_worker_ocr_and_resolution_error():
    cal = demo.calibration()
    w = Worker(Source(Mode.OBSERVE), cal, Event(), diagnostic=True, still=demo.still("menu")).launch()
    item = w.channel.get(timeout=30)
    assert item.evidence.screen == Stage.MENU and item.evidence.reading == Reading(10, 4700)
    w.thread.join(4)
    bad = Worker(Source(Mode.OBSERVE), cal, Event(), snapshot=True, still=demo.still("menu")[:400]).launch()
    error = bad.channel.get(timeout=5)
    assert isinstance(error, ValueError) and "изменился" in str(error)


def test_focus_loss_after_first_capture_is_immediate(monkeypatch):
    class Capture:
        grabs = 0

        def __init__(self, target):
            pass

        def grab(self):
            if self.grabs:
                raise InactiveWindow("Фокус потерян")
            self.grabs += 1
            return demo.still("game")

        def close(self):
            pass

    monkeypatch.setattr(worker, "LiveCapture", Capture)
    w = Worker(Source(Mode.OBSERVE, Window(1, 2, "test")), demo.calibration(), Event()).launch()
    assert w.channel.get(timeout=5).evidence.screen == Stage.PLAY
    assert isinstance(w.channel.get(timeout=5), InactiveWindow)
    w.thread.join(1)
    assert not w.thread.is_alive()


def test_worker_cancelled_before_launch_has_no_pixels():
    w = Worker(Source(Mode.DEMO), demo.calibration(), Event())
    w.stop()
    w.launch()
    w.thread.join(3)
    assert not w.thread.is_alive() and w.channel.empty()
