from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QProgressBar, QSizePolicy, QWidget

from .domain import Mode, Stage
from .widgets import LIME, MUTE, FrameCanvas, button, clock_text, layout, mark, panel, row, title


class SessionPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        main = layout("v", self, space=13)
        self.mode = QComboBox()
        for mode in (Mode.OBSERVE, Mode.SNAPSHOTS, Mode.REPLAY, Mode.TRAINING):
            self.mode.addItem(mode.value, mode.value)
        self.mode.setMinimumWidth(166)
        self.source_btn = button("Выбрать окно", "monitor", host.pick_source)
        self.folder_btn = button("Кадры", "folder-open", host.pick_folder)
        self.folder_btn.hide()
        self.source_note = title("", "muted")
        self.source_note.setMinimumWidth(20)
        self.source_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.example = button(
            "Пример",
            "circle-play",
            host.example,
            "link",
            "Проверить распознавание на сгенерированных кадрах",
        )
        sources = row(self.mode, self.source_btn, self.folder_btn, self.source_note, self.example)
        sources.setStretchFactor(self.source_note, 1)
        main.addLayout(sources)

        metrics, grid = panel("metrics", "h", (0, 14, 0, 14), 0)
        self.values = []
        for i, (name, symbol) in enumerate(
            (
                ("Этап", "activity"),
                ("XP за сессию", "zap"),
                ("До цели", "target"),
                ("Матчи", "layers"),
                ("Время", "timer"),
            )
        ):
            if i:
                sep, _ = panel("separator", margin=0)
                sep.setFixedWidth(1)
                grid.addWidget(sep)
            column = layout("v", margin=(16, 0, 12, 0), space=4)
            column.addLayout(
                row(mark(symbol, LIME if i == 1 else MUTE, 15), title(name, "muted"), None, space=7)
            )
            number = title("", "stage" if not i else "metric")
            number.setMinimumHeight(33)
            number.setMinimumWidth(1)
            number.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            if i == 1:
                number.setStyleSheet("color:#bafa63")
            column.addWidget(number)
            self.values.append(number)
            grid.addLayout(column, (24, 19, 18, 16, 20)[i])
        main.addWidget(metrics)

        preview, body = panel("preview", margin=(14, 12, 14, 13), space=10)
        self.state_badge = title("Нет сигнала", "hint")
        self.regions = QCheckBox("Области")
        self.regions.setChecked(True)
        self.regions.toggled.connect(self.overlay)
        self.measure = title("", "mono")
        body.addLayout(
            row(
                mark("scan-eye", LIME),
                title("Предпросмотр", "subtitle"),
                self.state_badge,
                None,
                self.measure,
                self.regions,
            )
        )
        self.canvas = FrameCanvas("")
        overlay = layout("v", self.canvas, 8, 7)
        self.empty = QWidget()
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        stack = layout("v", self.empty, space=7)
        self.symbol = mark("monitor-play", LIME, 44)
        stack.addWidget(self.symbol, 0, Qt.AlignmentFlag.AlignHCenter)
        self.hero = title("Подключите окно CS2", "big")
        self.hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stack.addWidget(self.hero)
        self.instruction = title("Откройте меню игры и укажите области ранга и XP.", "body", True)
        self.instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stack.addWidget(self.instruction)
        self.setup = button("Калибровка", "scan", lambda: host.show_page(1), "primary")
        self.setup.setMinimumHeight(37)
        self.test = button("Проверить на примере", "circle-play", host.example)
        stack.addSpacing(6)
        stack.addLayout(row(None, self.setup, self.test, None))
        overlay.addStretch()
        overlay.addWidget(self.empty)
        overlay.addStretch()
        body.addWidget(self.canvas, 1)
        self.status = title("", "body", True)
        self.status.setMinimumHeight(38)
        self.status.setMaximumHeight(65)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.action = button("Настроить", "arrow-right", host.fix, "link")
        status_row = row(mark("info", MUTE, 17), self.status, self.action)
        status_row.setStretchFactor(self.status, 1)
        body.addLayout(status_row)
        main.addWidget(preview, 1)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        main.addWidget(self.progress)
        self.start = button("Старт", "play", host.start, "primary")
        self.pause = button("Пауза", "pause", host.pause)
        self.after = button("Завершить после матча", "flag", host.finish_after)
        self.stop = button("Стоп  F8", "square", host.stop, "danger")
        self.start.setMinimumWidth(136)
        self.stop.setMinimumWidth(140)
        for b in (self.start, self.pause, self.after, self.stop):
            b.setMinimumHeight(42)
        main.addLayout(row(self.start, self.pause, self.after, None, self.stop))
        self.mode.currentIndexChanged.connect(host.mode_changed)

    def overlay(self, checked):
        self.canvas.outlines = checked
        self.canvas.update()

    def update_metrics(self, s, limits):
        goal = s.limits.goal if s else limits.goal
        cap = s.limits.matches if s else limits.matches
        training = s.mode == Mode.TRAINING if s else self.host.training()
        stage = s.stage.value if s else "Ожидание"
        if s and s.waiting_for_result:
            stage = "Между замерами"
        gains = s.earned if s else 0
        data = [
            stage,
            "—" if training else f"+{gains}",
            "—" if training else str(max(0, goal - gains)),
            f"{len(s.matches) if s else 0} / {cap}",
            clock_text(s.elapsed if s else 0),
        ]
        for label, text in zip(self.values, data):
            label.setText(text)
            label.setToolTip(text)
        if len(stage) >= 13:
            self.values[0].setStyleSheet("font-size:14px")
        else:
            self.values[0].setStyleSheet("")
        self.progress.setRange(0, cap if training else goal)
        self.progress.setValue(len(s.matches) if s and training else min(goal, gains))

    def show_frame(self, analysis, cal):
        screen = analysis.evidence.screen
        prefix = "end_" if screen == Stage.RESULT else ""
        boxes = {}
        for k, r in cal.boxes.items():
            if k.startswith("end_") != bool(prefix) and k.removeprefix("end_") in ("level", "xp", "left"):
                continue
            if k in ("bar", "xp", "level", "left") and screen != Stage.MENU:
                continue
            if k in ("timer", "hp", "ammo") and screen not in (Stage.PLAY, Stage.RESPAWN):
                continue
            boxes[k] = r
        self.empty.hide()
        self.canvas.set_frame(analysis.frame, boxes, analysis.scores)
        tag = screen.value if screen else "Экран не распознан"
        self.state_badge.setText("Пример · " + tag if self.host.session.mode == Mode.DEMO else tag)
        self.measure.setText(str(analysis.evidence.reading or self.host.session.last or ""))

    def clear(self):
        self.empty.show()
        self.canvas.hint = ""
        self.canvas.set_frame(None)
        self.state_badge.setText("Нет сигнала")
        self.measure.clear()
