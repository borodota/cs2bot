"""Optional interactive Windows check. Only this process' own test card is eligible."""

import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    if os.name != "nt":
        raise SystemExit("Для этого теста нужен интерактивный рабочий стол Windows")
    from dropdesk import demo, windows

    windows.use_physical_coordinates()
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication, QLabel

    from dropdesk.capture import LiveCapture
    from dropdesk.domain import Reading
    from dropdesk.vision import Recognizer
    from dropdesk.widgets import qimage

    app = QApplication([])
    card = QLabel()
    card.setWindowTitle("DropDesk XP · проверка экрана")
    card.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
    card.setFixedSize(demo.WIDTH, demo.HEIGHT)
    card.setPixmap(QPixmap.fromImage(qimage(demo.still("menu"))))
    card.show()
    target = windows.Window(int(card.winId()), os.getpid(), "test")
    expected = windows._exe(os.getpid())
    started = time.monotonic()

    def probe():
        if windows.get_focus() != target.hwnd and time.monotonic() - started < 10:
            QTimer.singleShot(250, probe)
            return
        try:
            if windows._pid(target.hwnd) != os.getpid() or not expected:
                raise RuntimeError("Тестовое окно недоступно")
            # Substitute only the process-name predicate inside this test.
            # No executable is renamed and no window belonging to a game is used.
            original = windows._exe

            def fixture_name(pid):
                if pid != os.getpid() or original(pid) != expected:
                    raise RuntimeError("Отказ от снимка постороннего окна")
                return "cs2.exe"

            with patch.object(windows, "_exe", fixture_name):
                _, _, width, height = windows.geometry(target)
                if (width, height) != (demo.WIDTH, demo.HEIGHT):
                    raise RuntimeError("Для тестовой карточки нужен масштаб дисплея 100%")
                capture = LiveCapture(target)
                try:
                    frame = capture.grab()
                finally:
                    capture.close()
            reader = Recognizer(demo.calibration())
            try:
                pair = reader.analyze(frame, 0).evidence.reading
            finally:
                reader.reader.close()
            if pair != Reading(10, 4700):
                raise RuntimeError("Показания тестовой карточки не совпали")
            print("OK · mss ·", pair, flush=True)
            app.exit(0)
        except Exception as exc:
            print("Ошибка проверки окна ·", exc, flush=True)
            app.exit(1)

    QTimer.singleShot(900, probe)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
