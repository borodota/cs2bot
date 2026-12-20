import csv

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QMessageBox, QWidget

from .domain import Mode
from .widgets import button, clock_text, fill_table, layout, local_date, panel, row, table, title


class HistoryPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.rows = []
        box = layout("v", self, space=12)
        box.addLayout(
            row(title("История сессий", "big"), None, button("Сохранить CSV", "download", self.export))
        )
        self.week_info = title("", "body", True)
        box.addWidget(self.week_info)
        self.sessions = table(["Начало", "Режим", "Карта", "Матчи", "XP", "Время", "Состояние"])
        self.sessions.currentCellChanged.connect(self.details)
        box.addWidget(self.sessions, 3)
        info, line = panel(margin=12)
        self.reason = title("", "body", True)
        self.review_btn = button("Фрагмент", "image", self.review)
        self.exclude_btn = button("Исключить из недели", "rotate-ccw", self.toggle_exclusion, "flat")
        line.addLayout(
            row(
                title("Замеры"),
                None,
                self.exclude_btn,
                self.review_btn,
                button("Удалить фрагменты", "trash-2", self.clear, "flat"),
            )
        )
        line.addWidget(self.reason)
        self.matches = table(["Матч", "До", "После", "Прирост", "Источник"])
        line.addWidget(self.matches, 1)
        box.addWidget(info, 2)

    def load(self):
        weekly = self.host.db.weekly(self.host.pid)
        self.week_info.setText(
            f"По наблюдениям за неделю · {weekly['xp']} XP · {weekly['matches']} матчей. Повторы, тренировки и примеры показаны отдельно."
        )
        self.rows = self.host.db.sessions(self.host.pid)
        self.sessions.blockSignals(True)
        fill_table(
            self.sessions,
            [
                (
                    local_date(r["started"]),
                    r["mode"],
                    r["map_name"] or "—",
                    r["n"],
                    f"+{r['earned']}",
                    clock_text(r["elapsed"]),
                    "Исключено" if r["excluded"] else r["stage"],
                )
                for r in self.rows
            ],
        )
        self.sessions.blockSignals(False)
        if self.rows:
            self.sessions.selectRow(0)
        self.details()

    def details(self, *_):
        i = self.sessions.currentRow()
        if not 0 <= i < len(self.rows):
            self.reason.setText("Здесь появятся показания до и после матча")
            self.matches.setRowCount(0)
            self.review_btn.setEnabled(False)
            self.exclude_btn.hide()
            return
        r = self.rows[i]
        self.exclude_btn.setVisible(r["ended"] is not None and r["mode"] in (Mode.OBSERVE, Mode.SNAPSHOTS))
        self.exclude_btn.setText("Вернуть в расчёт" if r["excluded"] else "Исключить из недели")
        self.reason.setText(f"{r['reason']} · Цель {r['goal']} XP")
        self.review_btn.setEnabled(bool(self.host.db.review(r["id"])))
        fill_table(
            self.matches,
            [
                (
                    m["position"],
                    m["before"] or "—",
                    m["after"] or "—",
                    f"+{m['gain']} XP",
                    ("Вручную" if m["manual"] else "OCR") if m["before"] else "Тренировка",
                )
                for m in self.host.db.matches(r["id"])
            ],
        )

    def toggle_exclusion(self):
        i = self.sessions.currentRow()
        if not 0 <= i < len(self.rows):
            return
        selected = self.rows[i]
        exclude = not selected["excluded"]
        question = (
            "Исключить замеры этой сессии из недельного расчёта? Сама запись останется."
            if exclude
            else "Вернуть эти замеры в недельный расчёт?"
        )
        if QMessageBox.question(self, "Недельный XP", question) == QMessageBox.StandardButton.Yes:
            self.host.db.exclude(self.host.pid, selected["id"], exclude)
            self.load()
            self.sessions.selectRow(i)
            self.host.refresh_week()

    def review(self):
        i = self.sessions.currentRow()
        if i < 0:
            return
        data = self.host.db.review(self.rows[i]["id"])
        if not data:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Последний фрагмент для сверки")
        line = layout("v", dialog, 16)
        p = QPixmap()
        p.loadFromData(data)
        t = title("")
        t.setPixmap(p.scaledToWidth(min(860, p.width())))
        line.addWidget(t)
        line.addWidget(button("Закрыть", "x", dialog.accept))
        dialog.exec()

    def clear(self):
        if (
            QMessageBox.question(
                self,
                "Фрагменты",
                "Удалить из истории все фрагменты сверки этого профиля? Замеры останутся.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.host.db.forget_reviews(self.host.pid)
            self.details()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Сохранить до 500 последних сессий", "DropDeskXP.csv", "CSV (*.csv)"
        )
        if not name:
            return
        with open(name, "w", newline="", encoding="utf-8-sig") as file:
            out = csv.writer(file, delimiter=";")
            out.writerow(
                [
                    "Начало",
                    "Режим",
                    "Карта",
                    "Цель",
                    "XP",
                    "Матчи",
                    "Время",
                    "Этап",
                    "Итог",
                    "Исключено вручную",
                ]
            )
            for r in self.rows:
                map_name = r["map_name"]
                if map_name.lstrip().startswith(("=", "+", "-", "@")):
                    map_name = "'" + map_name
                out.writerow(
                    [
                        local_date(r["started"]),
                        r["mode"],
                        map_name,
                        r["goal"],
                        r["earned"],
                        r["n"],
                        clock_text(r["elapsed"]),
                        r["stage"],
                        r["reason"],
                        "Да" if r["excluded"] else "Нет",
                    ]
                )


class EventsPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        box = layout("v", self, space=12)
        self.errors = QCheckBox("Только ошибки")
        self.errors.toggled.connect(self.load)
        box.addLayout(
            row(title("Журнал", "big"), None, self.errors, button("Обновить", "refresh-cw", self.load))
        )
        self.events = table(["Время", "Режим", "Этап", "Сообщение"])
        box.addWidget(self.events, 1)
        self.detail = title("Выберите событие, чтобы прочитать сообщение целиком", "body", True)
        self.events.currentCellChanged.connect(self.details)
        box.addWidget(self.detail)

    def load(self, *_):
        records = self.host.db.events(self.host.pid, self.errors.isChecked())
        fill_table(
            self.events, [(local_date(e["at"]), e["mode"], e["stage"], e["message"]) for e in records]
        )
        self.detail.setText(
            "Выберите событие, чтобы прочитать сообщение целиком" if records else "Событий пока нет"
        )

    def details(self, r, *_):
        if r >= 0 and self.events.item(r, 3):
            self.detail.setText(self.events.item(r, 3).text())
