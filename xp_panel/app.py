"""DropDesk XP for Windows 11 x64. Launch with Python 3.12 or the packaged EXE."""

import argparse
import os
import sys
import traceback
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="DropDesk XP")
    parser.add_argument("--demo", action="store_true", help="Отдельный сеанс с базой в памяти")
    parser.add_argument("--self-test", type=Path, help="Локальная самопроверка с отчётом JSON")
    args = parser.parse_args()
    if args.self_test:
        args.self_test = args.self_test.absolute()
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    # The Windows OCR library opens traineddata using narrow paths.
    # Set the base once, before starting any worker or file dialog.
    if os.name == "nt":
        os.chdir(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)))
    from dropdesk.windows import EmergencyKey, use_physical_coordinates

    use_physical_coordinates()
    from PySide6.QtCore import QLockFile, QStandardPaths
    from PySide6.QtWidgets import QApplication, QMessageBox

    from dropdesk.storage import Ledger
    from dropdesk.widgets import install_style
    from dropdesk.window import Window

    app = QApplication([sys.argv[0]])
    app.setApplicationName("DropDesk XP")
    install_style(app)
    if args.self_test:
        from dropdesk.selftest import run

        return run(app, args.self_test)
    lock = None
    db_path = ":memory:"
    if not args.demo:
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
        folder.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(folder / "panel.lock"))
        if not lock.tryLock(100):
            QMessageBox.information(None, "DropDesk XP", "Панель уже запущена или папка данных недоступна")
            return 1
        db_path = folder / "dropdesk.sqlite3"
    db = Ledger(db_path)
    hotkey = EmergencyKey()
    hotkey.start()
    try:
        w = Window(db, hotkey)
        if args.demo:
            w.setWindowTitle("DropDesk XP · Демо без сохранения")

        def handle(kind, error, tb):
            if w.worker:
                w.stop_worker()
            if w.session and w.session.active:
                w.session.pause("Внутренняя ошибка. Наблюдение приостановлено", error=True)
                w.persist()
            if w.inspecting:
                w.inspecting = False
                w.ready()
            if sys.stderr is not None:
                traceback.print_exception(kind, error, tb)
            w.report(f"{kind.__name__} · {str(error)[:350]}")

        sys.excepthook = handle
        w.show()
        return app.exec()
    finally:
        hotkey.close()
        db.close()
        if lock:
            lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
