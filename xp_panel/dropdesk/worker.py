"""A disposable capture thread. Stopping drops its private outbox."""

import threading
import time
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from queue import Full, Queue

from .calibration import Calibration
from .capture import INTERVAL, FrameGuard, LiveCapture, replay
from .demo import demo_frames
from .domain import Mode
from .vision import Analysis, Recognizer
from .windows import InactiveWindow, Window, WindowError, geometry


@dataclass(frozen=True)
class Source:
    mode: Mode
    target: Window | None = None
    recording: Path | None = None

    @property
    def live(self):
        return self.mode in (Mode.OBSERVE, Mode.TRAINING, Mode.SNAPSHOTS)


class Worker:
    """Recognition never blocks the UI. No cross-thread SQLite or GUI calls."""

    def __init__(
        self,
        source: Source,
        calibration: Calibration,
        emergency: threading.Event,
        start=0,
        diagnostic=False,
        still=None,
        snapshot=False,
    ):
        self.source = source
        self.calibration = Calibration.loads(calibration.dumps())
        self.emergency = emergency
        self.start = start
        self.diagnostic = diagnostic
        self.once = diagnostic or snapshot
        self.still = still
        self.channel: Queue[Analysis | Exception | None] = Queue(maxsize=1)
        self.cancelled = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="DropDesk-capture")

    def launch(self):
        self.thread.start()
        return self

    def stop(self):
        self.cancelled.set()

    def _active(self):
        return not self.cancelled.is_set() and not self.emergency.is_set()

    def _send(self, result):
        while self._active():
            try:
                self.channel.put(result, timeout=0.05)
                break
            except Full:
                continue

    def _run(self):
        live = stream = recognizer = None
        try:
            if self.once and self.still is not None:
                stream = iter((self.still,))
            elif self.source.live:
                if not self.source.target:
                    raise WindowError("Сначала выберите окно CS2")
                live = LiveCapture(self.source.target)
            elif self.source.mode == Mode.DEMO:
                stream = islice(demo_frames(), self.start, None)
            else:
                if not self.source.recording:
                    raise ValueError("Выберите запись")
                stream = replay(self.source.recording, self.start)

            if not self.once or self.diagnostic:
                recognizer = Recognizer(self.calibration)
            guard = FrameGuard()
            deadline = time.monotonic() + 14
            seq = self.start
            while self._active():
                tick = time.monotonic()
                if live:
                    try:
                        if self.once:
                            # Leave time to open a transient rank tooltip after switching.
                            geometry(self.source.target)
                            if self.cancelled.wait(3.0) or not self._active():
                                return
                        frame = live.grab()
                    except InactiveWindow:
                        # Give the user a chance to switch after pressing Start.
                        if seq > self.start or time.monotonic() >= deadline:
                            raise
                        self.cancelled.wait(0.15)
                        continue
                    guard.check(frame, tick)
                else:
                    frame = next(stream, None)
                    if frame is None:
                        self._send(None)
                        return
                if not self._active():
                    return
                if recognizer is None:
                    from .domain import Observation

                    self.calibration.bind_size((frame.shape[1], frame.shape[0]))
                    item = Analysis(Observation(seq, None), frame)
                else:
                    item = recognizer.analyze(
                        frame, seq, diagnostic=self.diagnostic, training=self.source.mode == Mode.TRAINING
                    )
                self._send(item)
                if self.once:
                    return
                seq += 1
                self.cancelled.wait(max(0.0, INTERVAL - (time.monotonic() - tick)))
        except Exception as exc:
            self._send(exc)
        finally:
            if recognizer is not None:
                recognizer.reader.close()
            if live is not None:
                live.close()
            if hasattr(stream, "close"):
                stream.close()
