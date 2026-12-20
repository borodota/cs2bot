"""Offline release smoke check. No foreground window, keyboard or user database."""

import json
import platform
import sys
import tempfile
import traceback
from pathlib import Path

import cv2

from . import __version__, demo
from .capture import INTERVAL, replay
from .domain import Limits, Mode, Reading, Stage
from .recordings import compare, encode_frame
from .session import Session
from .stage_model import StageModel, build
from .storage import Ledger
from .vision import Recognizer
from .window import Window
from .windows import EmergencyKey


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(app, work, report):
    # Exercise non-ASCII paths and the PNG reader on disk, as in a real replay.
    samples = work / "Проверка 01"
    samples.mkdir()
    for i, frame in enumerate(demo.demo_frames()):
        ok, data = cv2.imencode(".png", frame)
        require(ok, "PNG")
        (samples / f"frame{i}.png").write_bytes(data.tobytes())
    db = Ledger(work / "test.sqlite3")
    reader = Recognizer(demo.calibration())
    gui = None
    try:
        s = Session(Mode.REPLAY, Limits())
        sid = db.begin(1, s, "Тестовая запись")
        stages = []
        for i, frame in enumerate(replay(samples)):
            packet = reader.analyze(frame, i)
            s.feed(packet.evidence, i * INTERVAL)
            s.feed(packet.evidence, i * INTERVAL)
            if not stages or s.stage != stages[-1]:
                stages.append(s.stage)
        marker = reader.cal.boxes["menu"].crop(demo.still("menu"))
        reader.reader.text(marker, "rus", False)
        db.save(sid, s)
        db.save(sid, s)
        require(s.stage == Stage.STOPPED and s.remaining == 0 and s.earned == 480, "XP +480")
        require(s.initial == Reading(10, 4700) and s.last == Reading(11, 180), "profile readings")
        require(len(db.matches(sid)) == 1 and not db.weekly(1)["xp"], "ledger isolation")
        report.update(
            frames=i + 1,
            stages=stages,
            gain=s.earned,
            matches=len(s.matches),
            left=s.remaining,
            weekly_from_replay=db.weekly(1)["xp"],
            start=str(s.initial),
            end=str(s.last),
            reason=s.events[-1].message,
        )
        pair = compare(demo.still("menu"), demo.still("menu"))
        require(pair.reliable, "OpenCV ORB")
        report["orb_inliers"] = pair.inliers
        records = []
        for group in ("training", "validation"):
            for key in ("game", "menu"):
                image = demo.still(key).copy()
                if group == "validation":
                    cv2.rectangle(image, (20, 20), (70, 42), (160, 190, 110), -1)
                records.append(dict(collection=group, label=key, png=encode_frame(image)))
        model, stats = build(records, "validation")
        require(not stats["errors"] and StageModel(model).predict(demo.still("menu"))[0] == "menu", "ONNX")
        report["screen_model"] = stats
        gui = Window(db, EmergencyKey())
        gui.show()
        for index in range(len(gui.pages)):
            gui.show_page(index)
            app.processEvents()
            require(not gui.grab().isNull(), f"Qt page {index}")
        require(gui.worker is None and gui.session is None, "idle start")
        report["gui_pages"] = len(gui.pages)
    finally:
        if gui:
            gui.close()
        reader.reader.close()
        db.close()


def run(app, path: Path):
    report = dict(
        ok=False,
        version=__version__,
        python=platform.python_version(),
        platform=sys.platform,
        frozen=bool(getattr(sys, "frozen", False)),
        source="synthetic",
    )
    try:
        with tempfile.TemporaryDirectory(prefix="DropDeskXP-") as directory:
            verify(app, Path(directory), report)
        report["ok"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if report["ok"] else 1
