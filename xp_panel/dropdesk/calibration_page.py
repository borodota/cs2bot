from pathlib import Path

import cv2
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QWidget,
)

from .calibration import LABELS, Calibration, guidance
from .capture import VIDEOS, load_image
from .widgets import LIME, FrameCanvas, button, icon, layout, panel, row, title


def pick_frame(parent):
    path, _ = QFileDialog.getOpenFileName(
        parent,
        "Выберите свой кадр или запись",
        "",
        "Кадр или видео (*.png *.jpg *.jpeg *.bmp *.mp4 *.mkv *.avi *.webm *.mov)",
    )
    if not path:
        return None
    if Path(path).suffix.lower() not in VIDEOS:
        return load_image(Path(path))
    video = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
    try:
        if not video.isOpened():
            raise ValueError("Видео не открылось")
        sec, ok = QInputDialog.getDouble(parent, "Кадр записи", "Секунд от начала записи", 0, 0, 86400, 2)
        if not ok:
            return None
        if sec > 0:
            video.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ok, frame = video.read()
        if not ok:
            raise ValueError("Кадр не найден. Проверьте время в записи")
        return frame
    finally:
        video.release()


class CalibrationPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.frame = None
        self.cal = Calibration()
        self.analysis = None
        root = layout("v", self, space=12)
        self.capture = button("Снимок окна", "camera", self.live)
        self.test_frame = button("Проверить", "scan-text", self.test)
        self.test_live = button("Проверить в CS2", "monitor-play", self.check_live)
        self.finish = button("Готово", "check", self.done, "primary")
        root.addLayout(
            row(
                title("Калибровка", "big"),
                None,
                button("Из файла", "image-plus", self.choose),
                self.capture,
                self.test_frame,
                self.finish,
            )
        )
        top = layout("h", space=12)
        root.addLayout(top, 1)
        left, items = panel(margin=12)
        left.setFixedWidth(225)
        top.addWidget(left)
        self.count = title("", "good")
        items.addLayout(row(title("Области", "subtitle"), None, self.count))
        self.areas = QListWidget()
        self.areas.setIconSize(QSize(16, 16))
        self.areas.setSpacing(1)
        for key, label in LABELS.items():
            obj = QListWidgetItem(label)
            obj.setData(Qt.ItemDataRole.UserRole, key)
            self.areas.addItem(obj)
        items.addWidget(self.areas, 1)
        self.requirement = title("Первые 5 нужны для учёта XP", "muted")
        items.addWidget(self.requirement)
        items.addLayout(
            row(
                button("Убрать", "trash-2", self.remove, "flat"),
                button("Сброс", "rotate-ccw", self.reset, "flat"),
                space=3,
            )
        )
        right, box = panel(margin=14, space=10)
        top.addWidget(right, 1)
        self.current = title("")
        self.size_note = title("", "mono")
        box.addLayout(row(self.current, None, self.size_note))
        self.help = title("", "body", True)
        self.help.setMinimumHeight(36)
        box.addWidget(self.help)
        self.canvas = FrameCanvas("Загрузите снимок или выберите «Снимок окна»", True)
        self.canvas.selected.connect(self.assign)
        box.addWidget(self.canvas, 1)
        self.note = title("", "good", True)
        self.note.setMinimumHeight(32)
        box.addWidget(self.note)
        self.all_boxes = QCheckBox("Все области")
        self.all_boxes.toggled.connect(self.refresh)
        box.addLayout(row(self.all_boxes, None, button("Далее", "arrow-right", self.next), self.test_live))
        fields, form = panel("bar", margin=12, space=7)
        self.lang = QComboBox()
        self.lang.addItem("Русский", "rus")
        self.lang.addItem("English", "eng")
        self.map_name = QLineEdit()
        self.map_name.setMaxLength(48)
        self.map_name.setPlaceholderText("Название карты")
        self.sensitivity = QLineEdit()
        self.sensitivity.setMaxLength(20)
        self.sensitivity.setPlaceholderText("По желанию")
        self.bindings = QLineEdit()
        self.bindings.setMaxLength(128)
        self.bindings.setPlaceholderText("Заметка о клавишах")
        form.addLayout(
            row(
                title("Язык CS2", "muted"),
                self.lang,
                title("Карта DM", "muted"),
                self.map_name,
                title("Чувствительность", "muted"),
                self.sensitivity,
                self.bindings,
                space=7,
            )
        )
        form.addWidget(
            title(
                "Изменения сохраняются для выбранного профиля. Чувствительность и клавиши записываются только как заметки.",
                "muted",
                True,
            )
        )
        root.addWidget(fields)
        self.areas.currentRowChanged.connect(self.refresh)
        for field in (self.map_name, self.sensitivity, self.bindings):
            field.editingFinished.connect(self.save)
        self.lang.activated.connect(self.save)
        self.areas.setCurrentRow(0)

    @property
    def key(self):
        return self.areas.currentItem().data(Qt.ItemDataRole.UserRole)

    def load(self, cal):
        self.cal = cal
        self.frame = None
        self.analysis = None
        self.map_name.setText(cal.map_name)
        self.sensitivity.setText(cal.sensitivity)
        self.bindings.setText(cal.bindings)
        self.lang.setCurrentIndex(self.lang.findData(cal.language))
        self.areas.setCurrentRow(0)
        self.refresh()

    def save(self, *_):
        if self.host.busy():
            return
        self.cal.map_name = self.map_name.text().strip()
        self.cal.language = self.lang.currentData()
        self.cal.sensitivity = self.sensitivity.text().strip()
        self.cal.bindings = self.bindings.text().strip()
        self.host.db.save_calibration(self.host.pid, self.cal)
        self.host.ready()

    def refresh(self, *_):
        if self.areas.currentItem() is None:
            return
        for i, k in enumerate(LABELS):
            it = self.areas.item(i)
            it.setIcon(
                icon("circle-check", LIME, 15) if k in self.cal.boxes else icon("circle-dot", "#617387", 15)
            )
        self.count.setText(f"{len(self.cal.boxes)}/{len(LABELS)}")
        self.size_note.setText(
            f"{self.cal.width} × {self.cal.height}" if self.cal.width else "Размер с кадра"
        )
        self.current.setText(f"{self.areas.currentRow() + 1}. {LABELS[self.key]}")
        self.help.setText(guidance(self.key))
        self.test_frame.setEnabled(self.frame is not None)
        self.canvas.set_frame(
            self.frame, self.cal.boxes, focus=None if self.all_boxes.isChecked() else self.key
        )
        summary = "Обведите нужную область мышью"
        if self.key in self.cal.boxes:
            summary = "Область сохранена. Проверьте её на кадре"
        if self.analysis is not None:
            k = self.key
            text = self.analysis.text.get(k, "")
            if k in self.analysis.scores:
                summary = f"Сходство с образцом {self.analysis.scores[k]:.0%} · {text[:64] or 'Без текста'}"
            elif k == "bar":
                summary = "Проверьте границы шкалы на снимке"
            elif k in self.cal.boxes:
                summary = "Прочитано · " + (text[:72] or "Нет данных")
            if self.analysis.evidence.reading:
                summary += "   /   " + str(self.analysis.evidence.reading)
            elif self.analysis.detail:
                summary += "   /   " + self.analysis.detail
        self.note.setText(summary)

    def next(self):
        self.areas.setCurrentRow((self.areas.currentRow() + 1) % len(LABELS))

    def assign(self, rect):
        if self.frame is None or self.host.busy():
            return
        try:
            self.cal.assign(self.key, rect, self.frame)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.analysis = None
        self.save()
        self.refresh()

    def done(self):
        self.save()
        missing = self.host.missing_areas()
        if missing:
            self.areas.setCurrentRow(list(LABELS).index(missing[0]))
            self.note.setText("Ещё нужны области — " + ", ".join(LABELS[k] for k in missing))
            return
        self.host.show_page(0)

    def remove(self):
        self.cal.remove(self.key)
        self.analysis = None
        self.save()
        self.refresh()

    def reset(self):
        if (
            QMessageBox.question(
                self, "Новая калибровка", "Сбросить области и размер окна для этого профиля?"
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.cal.boxes.clear()
        self.cal.templates.clear()
        self.cal.width = self.cal.height = 0
        self.frame = None
        self.analysis = None
        self.save()
        self.refresh()

    def choose(self):
        try:
            frame = pick_frame(self)
            if frame is not None:
                self.cal.bind_size((frame.shape[1], frame.shape[0]))
                self.frame = frame
                self.analysis = None
                self.save()
                self.refresh()
        except (ValueError, OSError) as exc:
            self.host.report(str(exc))

    def live(self):
        self.host.inspect(None, False)

    def test(self):
        if self.frame is not None:
            self.host.inspect(self.frame, True)

    def check_live(self):
        self.host.inspect(None, True)

    def show_analysis(self, analysis, diagnostic):
        self.frame = analysis.frame
        self.cal.bind_size((self.frame.shape[1], self.frame.shape[0]))
        self.analysis = analysis if diagnostic else None
        self.save()
        self.refresh()
