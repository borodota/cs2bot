from pathlib import Path

from PySide6.QtWidgets import QComboBox, QFileDialog, QLineEdit, QMessageBox, QWidget

from .calibration import LABELS, SCREENS
from .calibration_page import pick_frame
from .recordings import best_match, decode_frame, encode_frame
from .stage_model import StageModel, build
from .widgets import FrameCanvas, button, fill_table, layout, panel, row, table, title


class RecordingPage(QWidget):
    """Manual file selection only. This page never connects to a live window."""

    def __init__(self, host, category):
        super().__init__()
        self.host = host
        self.category = category
        self.stage = category == "stage"
        self.model = None
        self.frame = None
        self.rows = []
        root = layout("v", self, space=12)
        top = title("Модель экранов" if self.stage else "Маршруты", "big")
        root.addLayout(row(top, None, button("Открыть кадр", "image-plus", self.open)))
        message = (
            "Разметьте этапы интерфейса в разных записях. Модель сравнивает целые экраны. Она не выделяет игроков и не влияет на наблюдение."
            if self.stage
            else "Сохраните ориентиры на вашей карте с заметками о действиях. Откройте другой кадр и найдите похожий через ORB. Сравнение работает только на записях."
        )
        root.addWidget(title(message, "body", True))
        self.info = title("", "good", True)
        parts = layout("h", space=12)
        root.addLayout(parts, 1)
        left, items = panel(margin=12)
        left.setFixedWidth(323)
        self.group = QLineEdit()
        self.group.setPlaceholderText("Имя записи" if self.stage else "Карта или маршрут")
        self.group.setMaxLength(64)
        self.label = QComboBox() if self.stage else QLineEdit()
        if self.stage:
            for k in SCREENS:
                self.label.addItem(LABELS[k], k)
        else:
            self.label.setMaxLength(64)
            self.label.setPlaceholderText("Ориентир и заметка об участке")
        items.addWidget(title("Разметка" if self.stage else "Ключевые кадры"))
        items.addWidget(self.group)
        items.addWidget(self.label)
        items.addLayout(
            row(
                button("Добавить", "plus", self.add, "primary"),
                button("Убрать", "trash-2", self.delete, "flat"),
            )
        )
        self.table = table(["Запись", "Этап"] if self.stage else ["Маршрут", "Заметка"])
        self.table.cellDoubleClicked.connect(self.view_saved)
        items.addWidget(self.table, 1)
        items.addWidget(title("Двойной щелчок откроет кадр", "muted"))
        parts.addWidget(left)
        right, box = panel(margin=14)
        parts.addWidget(right, 1)
        self.canvas = FrameCanvas("Выберите кадр или момент из видео")
        box.addWidget(self.canvas, 1)
        box.addWidget(self.info)
        if self.stage:
            self.holdout = QComboBox()
            self.holdout.setMinimumWidth(80)
            box.addLayout(
                row(
                    title("Проверочная запись", "muted"),
                    self.holdout,
                    None,
                    button("Обучить", "cpu", self.train),
                )
            )
            box.addLayout(
                row(
                    button("Загрузить ONNX", "folder-open", self.load_model),
                    button("Проверить кадр", "scan", self.predict),
                    None,
                )
            )
        else:
            box.addWidget(button("Найти похожий кадр", "scan", self.compare))

    def load(self):
        self.model = None
        self.frame = None
        self.canvas.set_frame(None)
        self.info.setText(
            "Модель не загружена" if self.stage else "Для сравнения нужны сохранённые ориентиры"
        )
        self.group.setText("" if self.stage else self.host.db.calibration(self.host.pid).map_name)
        if not self.stage:
            self.label.clear()
        self.refresh()

    def refresh(self):
        self.rows = self.host.db.frames(self.host.pid, self.category)
        fill_table(
            self.table,
            [
                (r["collection"], LABELS.get(r["label"], r["label"]) if self.stage else r["label"])
                for r in self.rows
            ],
        )
        if self.stage:
            self.holdout.clear()
            self.holdout.addItems(sorted({r["collection"] for r in self.rows}))

    def open(self):
        try:
            frame = pick_frame(self)
            if frame is not None:
                self.frame = frame
                self.canvas.set_frame(frame)
                self.info.setText("Кадр открыт. Добавляйте только изображения без личных данных")
        except Exception as exc:
            self.host.report(str(exc))

    def add(self):
        if self.frame is None:
            return self.host.report("Сначала откройте свой кадр")
        label = self.label.currentData() if self.stage else self.label.text()
        if not label.strip() or not self.group.text().strip():
            return self.host.report("Заполните название записи и подпись кадра")
        self.host.db.add_frame(
            self.host.pid, self.category, self.group.text(), label, encode_frame(self.frame)
        )
        self.refresh()
        self.info.setText("Кадр сохранён локально для выбранного профиля")

    def view_saved(self, index, *_):
        if index < 0:
            return
        old = self.rows[index]
        self.group.setText(old["collection"])
        if self.stage:
            self.label.setCurrentIndex(self.label.findData(old["label"]))
        else:
            self.label.setText(old["label"])
        raw = self.host.db.db.execute(
            "SELECT png FROM frames WHERE profile=? AND id=?", (self.host.pid, old["id"])
        ).fetchone()
        self.frame = decode_frame(raw["png"])
        self.canvas.set_frame(self.frame)
        self.info.setText("Открыт сохранённый кадр")

    def delete(self):
        i = self.table.currentRow()
        if i < 0:
            return self.host.report("Выберите строку в таблице")
        if (
            QMessageBox.question(self, "Убрать кадр", "Удалить сохранённую копию кадра из панели?")
            == QMessageBox.StandardButton.Yes
        ):
            self.host.db.remove_frame(self.host.pid, self.rows[i]["id"])
            self.refresh()

    def compare(self):
        if self.frame is None:
            return self.host.report("Выберите кадр для сравнения")
        rows = self.host.db.frames(self.host.pid, "route", True)
        group = self.group.text().strip()
        match = best_match(self.frame, [r for r in rows if r["collection"] == group])
        if match is None:
            return self.host.report("Нет ориентиров этого маршрута. Проверьте название")
        note = match.note if match.reliable else "Нет надёжного совпадения"
        self.info.setText(
            f"{note} · Геометрия подтверждена для {match.inliers} из {match.matches} пар точек. Изменилось {match.changed:.0%} пикселей уменьшенного кадра"
        )

    def train(self):
        try:
            rows = self.host.db.frames(self.host.pid, "stage", True)
            raw, report = build(rows, self.holdout.currentText())
            name, _ = QFileDialog.getSaveFileName(
                self, "Сохранить модель экранов", "DropDeskScreen.onnx", "Модель ONNX (*.onnx)"
            )
            if not name:
                return
            Path(name).write_bytes(raw)
            self.model = StageModel(raw)
            self.info.setText(
                f"Обучение · {report['train_frames']} кадров. Проверка на «{report['holdout']}» · ошибок {len(report['errors'])} из {report['test_frames']}. Точность {report['accuracy']:.0%}"
            )
        except Exception as exc:
            self.host.report(str(exc))

    def load_model(self):
        name, _ = QFileDialog.getOpenFileName(self, "Модель экранов DropDesk", "", "ONNX (*.onnx)")
        if not name:
            return
        self.model = None
        try:
            self.model = StageModel.open(Path(name))
            self.info.setText(f"Загружена модель экранов · классов {len(self.model.labels)}")
        except Exception as exc:
            self.info.setText("Модель не загружена")
            self.host.report(str(exc))

    def predict(self):
        if self.model is None or self.frame is None:
            return self.host.report("Откройте кадр и загрузите модель экранов DropDesk")
        key, score = self.model.predict(self.frame)
        self.info.setText(f"Ближайший класс · {LABELS[key]}. Косинусное сходство {score:.2f} из 1")
