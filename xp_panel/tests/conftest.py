import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from dropdesk.domain import Limits, Mode, Observation, Reading, Stage
from dropdesk.session import Session
from dropdesk.storage import Ledger


class Scenario:
    """Feed frames with a controlled monotonic timeline and sequence numbers."""

    def __init__(self, mode=Mode.OBSERVE, limits=Limits()):
        self.session = Session(mode, limits)
        self.n = 0
        self.t = 0.0

    def send(self, stage, value=None, n=3, *, step=0.4):
        for _ in range(n):
            self.n += 1
            self.t += step
            self.session.feed(Observation(self.n, stage, value), self.t)
        return self.session

    def wait(self, seconds):
        self.t += seconds
        self.session.tick(self.t)
        return self.session

    def start(self, before=Reading(10, 4700)):
        self.send(Stage.MENU, before)
        assert self.session.stage == Stage.MENU
        return self.session

    def game(self, before=Reading(10, 4700)):
        if not self.session.initial and self.session.stage == Stage.CHECK:
            self.start(before)
        self.send(Stage.PLAY)
        assert self.session.stage == Stage.PLAY
        self.send(Stage.RESULT)
        assert self.session.stage == Stage.RESULT
        self.wait(2.1)
        return self.session

    def complete(self, after=Reading(11, 180)):
        self.game()
        return self.send(Stage.RESULT, after)


@pytest.fixture
def scenario():
    return Scenario


@pytest.fixture
def ledger():
    db = Ledger(":memory:")
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from dropdesk.widgets import install_style

    app = QApplication.instance() or QApplication(["DropDesk.Tests"])
    app.setQuitOnLastWindowClosed(False)
    install_style(app)
    return app
