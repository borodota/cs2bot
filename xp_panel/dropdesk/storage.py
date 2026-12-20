"""SQLite ledger for one desktop user. The game and Steam are never written to."""

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .calibration import Calibration
from .domain import Limits, Mode, Stage
from .session import Session

SCHEMA = """
CREATE TABLE IF NOT EXISTS options (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    legacy_id TEXT UNIQUE, goal INTEGER NOT NULL DEFAULT 450,
    cap INTEGER NOT NULL DEFAULT 10, minutes INTEGER NOT NULL DEFAULT 90,
    calibration TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY, profile INTEGER NOT NULL REFERENCES profiles(id),
    started INTEGER NOT NULL, ended INTEGER, mode TEXT NOT NULL, map_name TEXT NOT NULL,
    stage TEXT NOT NULL, goal INTEGER NOT NULL, cap INTEGER NOT NULL, minutes INTEGER NOT NULL,
    earned INTEGER NOT NULL DEFAULT 0, elapsed INTEGER NOT NULL DEFAULT 0,
    initial TEXT, last TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS matches (
    session INTEGER NOT NULL REFERENCES sessions(id), position INTEGER NOT NULL,
    at INTEGER NOT NULL, before TEXT, after TEXT, gain INTEGER NOT NULL,
    promoted INTEGER NOT NULL, manual INTEGER NOT NULL, PRIMARY KEY(session, position)
);
CREATE TABLE IF NOT EXISTS events (
    session INTEGER NOT NULL REFERENCES sessions(id), position INTEGER NOT NULL,
    at INTEGER NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL, problem INTEGER NOT NULL,
    PRIMARY KEY(session, position)
);
CREATE TABLE IF NOT EXISTS reviews (
    session INTEGER NOT NULL REFERENCES sessions(id), elapsed INTEGER NOT NULL,
    image BLOB NOT NULL, PRIMARY KEY(session, elapsed)
);
CREATE TABLE IF NOT EXISTS rewards (
    profile INTEGER NOT NULL REFERENCES profiles(id), week INTEGER NOT NULL,
    marked INTEGER NOT NULL, PRIMARY KEY(profile,week)
);
CREATE TABLE IF NOT EXISTS exclusions (
    session INTEGER PRIMARY KEY REFERENCES sessions(id)
);
CREATE TABLE IF NOT EXISTS frames (
    id INTEGER PRIMARY KEY, profile INTEGER NOT NULL REFERENCES profiles(id),
    category TEXT NOT NULL, collection TEXT NOT NULL, label TEXT NOT NULL,
    png BLOB NOT NULL, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS by_profile ON sessions(profile, started);
CREATE INDEX IF NOT EXISTS by_frame ON frames(profile, category);
"""


def week_start(timestamp: int, weekday=2, hour=1):
    """Configurable accounting boundary, Wednesday 01:00 UTC by default."""
    if not 0 <= weekday <= 6 or not 0 <= hour <= 23:
        raise ValueError("Проверьте начало учётной недели")
    t = datetime.fromtimestamp(timestamp, timezone.utc)
    dt = t.replace(hour=hour, minute=0, second=0, microsecond=0) - timedelta(
        days=(t.weekday() - weekday) % 7
    )
    if dt > t:
        dt -= timedelta(days=7)
    return int(dt.timestamp())


def alias(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 64 or not name.isprintable():
        raise ValueError("Укажите псевдоним от 1 до 64 печатных знаков")
    return name


class Ledger:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)
        with self.db:
            # Do not infer completion of a match or resume a capture after a crash.
            self.db.execute(
                """INSERT INTO events
                        SELECT s.id,(SELECT count(*) FROM events e WHERE e.session=s.id),
                               s.started+s.elapsed,?,?,1
                        FROM sessions s WHERE ended IS NULL""",
                (Stage.STOPPED, "Сеанс прерван при закрытии"),
            )
            self.db.execute(
                """UPDATE sessions SET stage=?, reason=?, ended=started+elapsed
                             WHERE ended IS NULL""",
                (Stage.STOPPED, "Сеанс прерван при закрытии"),
            )
            if not self.profiles():
                self.add_profile("Основной")

    def close(self):
        self.db.close()

    def profiles(self):
        return list(self.db.execute("SELECT id,name FROM profiles ORDER BY id"))

    def profile(self, pid):
        row = self.db.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
        if row is None:
            raise ValueError("Профиль недоступен")
        return row

    def add_profile(self, name):
        with self.db:
            return self.db.execute("INSERT INTO profiles(name) VALUES (?)", (alias(name),)).lastrowid

    def rename(self, pid, name):
        with self.db:
            self.db.execute("UPDATE profiles SET name=? WHERE id=?", (alias(name), pid))

    def import_dropdesk(self, path: Path):
        if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError("Локальная база DropDesk 0.4 не найдена или слишком велика")
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = raw.get("state", {}).get("accounts") or []
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError("Неизвестный формат списка профилей")
        total = 0
        with self.db:
            for a in rows:
                if not isinstance(a, dict):
                    continue
                sid = str(a.get("id", ""))
                if not (
                    sid.isascii()
                    and sid.isdigit()
                    and len(sid) == 17
                    and 76561197960265728 < int(sid) <= 76561197960265728 + 4294967295
                ):
                    continue
                try:
                    name = alias(str(a.get("name", "")))
                except ValueError:
                    name = "Steam " + sid[-5:]
                if self.db.execute("SELECT 1 FROM profiles WHERE legacy_id=?", (sid,)).fetchone():
                    continue
                if self.db.execute("SELECT 1 FROM profiles WHERE name=?", (name,)).fetchone():
                    name = name[:43] + " · " + sid
                total += self.db.execute(
                    "INSERT OR IGNORE INTO profiles(name,legacy_id) VALUES (?,?)", (name, sid)
                ).rowcount
        return total

    def calibration(self, pid):
        return Calibration.loads(self.profile(pid)["calibration"])

    def save_calibration(self, pid, cal):
        with self.db:
            self.db.execute("UPDATE profiles SET calibration=? WHERE id=?", (cal.dumps(), pid))

    def set_limits(self, pid, limits: Limits):
        with self.db:
            self.db.execute(
                "UPDATE profiles SET goal=?,cap=?,minutes=? WHERE id=?",
                (limits.goal, limits.matches, limits.minutes, pid),
            )

    def option(self, key, default=""):
        row = self.db.execute("SELECT value FROM options WHERE name=?", (key,)).fetchone()
        return row[0] if row else default

    def set_option(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO options VALUES(?,?)", (key, str(value)))

    def begin(self, pid, session: Session, map_name, now=None):
        t = int(time.time()) if now is None else now
        limits = session.limits
        with self.db:
            sid = self.db.execute(
                """INSERT INTO sessions(profile,started,mode,map_name,stage,goal,cap,minutes)
                VALUES (?,?,?,?,?,?,?,?)""",
                (
                    pid,
                    t,
                    session.mode,
                    map_name,
                    session.stage,
                    limits.goal,
                    limits.matches,
                    limits.minutes,
                ),
            ).lastrowid
            self._update(sid, session, t)
        return sid

    def save(self, sid, session: Session, crop: bytes | None = None, now=None):
        t = int(time.time()) if now is None else now
        with self.db:
            changed = self._update(sid, session, t)
            if changed and crop and session.need_review:
                self.db.execute(
                    "INSERT OR IGNORE INTO reviews VALUES(?,?,?)", (sid, int(session.elapsed), crop)
                )
                self.db.execute("""DELETE FROM reviews WHERE rowid NOT IN
                                 (SELECT rowid FROM reviews ORDER BY rowid DESC LIMIT 50)""")

    def _update(self, sid, s, t):
        end = t if s.stage == Stage.STOPPED else None
        updated = self.db.execute(
            """UPDATE sessions SET stage=?, ended=?, goal=?, earned=?, elapsed=?, initial=?,
                            last=?, reason=? WHERE id=? AND ended IS NULL AND mode=?""",
            (
                s.stage,
                end,
                s.limits.goal,
                s.earned,
                int(s.elapsed),
                str(s.initial or ""),
                str(s.last or ""),
                s.events[-1].message,
                sid,
                s.mode,
            ),
        )
        if not updated.rowcount:
            return False
        # Unique keys make repeat saves and delayed UI refreshes idempotent.
        self.db.executemany(
            "INSERT OR IGNORE INTO matches VALUES(?,?,?,?,?,?,?,?)",
            [
                (sid, m.number, t, str(m.before or ""), str(m.after or ""), m.gain, m.promoted, m.manual)
                for m in s.matches
            ],
        )
        self.db.executemany(
            "INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?)",
            [(sid, i, t, e.stage, e.message, e.problem) for i, e in enumerate(s.events)],
        )
        return True

    def sessions(self, pid):
        return self.db.execute(
            """SELECT s.*, (SELECT count(*) FROM matches m WHERE m.session=s.id) n,
                                  EXISTS(SELECT 1 FROM exclusions WHERE session=s.id) excluded
                                  FROM sessions s WHERE profile=? ORDER BY s.id DESC LIMIT 500""",
            (pid,),
        ).fetchall()

    def exclude(self, pid, sid, excluded):
        with self.db:
            if not self.db.execute(
                """SELECT 1 FROM sessions WHERE id=? AND profile=? AND
                                    mode IN (?,?) AND ended IS NOT NULL""",
                (sid, pid, Mode.OBSERVE, Mode.SNAPSHOTS),
            ).fetchone():
                raise ValueError("Выберите завершённую сессию наблюдения этого профиля")
            if excluded:
                self.db.execute("INSERT OR IGNORE INTO exclusions VALUES (?)", (sid,))
            else:
                self.db.execute("DELETE FROM exclusions WHERE session=?", (sid,))

    def matches(self, sid):
        return self.db.execute("SELECT * FROM matches WHERE session=? ORDER BY position", (sid,)).fetchall()

    def review(self, sid):
        row = self.db.execute(
            "SELECT image FROM reviews WHERE session=? ORDER BY rowid DESC LIMIT 1", (sid,)
        ).fetchone()
        return row[0] if row else None

    def forget_reviews(self, pid):
        with self.db:
            self.db.execute(
                "DELETE FROM reviews WHERE session IN (SELECT id FROM sessions WHERE profile=?)", (pid,)
            )

    def events(self, pid, only_errors=False):
        return self.db.execute(
            """SELECT e.*, s.mode FROM events e JOIN sessions s ON s.id=e.session
                                 WHERE s.profile=? AND e.problem>=? ORDER BY e.rowid DESC LIMIT 600""",
            (pid, int(only_errors)),
        ).fetchall()

    def weekly(self, pid, now=None):
        now = int(time.time()) if now is None else now
        week = week_start(now, int(self.option("weekday", "2")), int(self.option("hour", "1")))
        # A pair of identical positive readings can be saved both by a live run
        # and a two-measurement session. Credit that evidence only once per week.
        row = self.db.execute(
            """WITH observed AS (
                            SELECT m.*, row_number() OVER (
                                PARTITION BY m.before,m.after ORDER BY m.at,m.session,m.position
                            ) occurrence FROM matches m JOIN sessions s ON m.session=s.id
                            WHERE s.profile=? AND s.mode IN (?,?) AND m.at>=? AND m.at<?
                            AND NOT EXISTS (SELECT 1 FROM exclusions WHERE session=s.id))
                            SELECT COALESCE(sum(gain),0),count(*),COALESCE(max(promoted),0)
                            FROM observed WHERE occurrence=1 OR gain=0""",
            (pid, Mode.OBSERVE, Mode.SNAPSHOTS, week, week + 604800),
        ).fetchone()
        claimed = self.db.execute(
            "SELECT 1 FROM rewards WHERE profile=? AND week=?", (pid, week)
        ).fetchone()
        return dict(start=week, xp=row[0], matches=row[1], promoted=bool(row[2]), claimed=bool(claimed))

    def reward(self, pid, expected_week, received=True, now=None):
        if self.weekly(pid, now)["start"] != expected_week:
            raise ValueError("Неделя сменилась. Сначала проверьте набор в CS2")
        with self.db:
            if received:
                self.db.execute(
                    "INSERT OR IGNORE INTO rewards VALUES(?,?,?)",
                    (pid, expected_week, int(time.time()) if now is None else now),
                )
            else:
                self.db.execute("DELETE FROM rewards WHERE profile=? AND week=?", (pid, expected_week))

    def add_frame(self, pid, category, collection, label, png):
        if category not in ("route", "stage") or len(png) > 4_000_000:
            raise ValueError("Проверьте тип и размер кадра")
        with self.db:
            self.db.execute(
                "INSERT INTO frames(profile,category,collection,label,png,created) VALUES(?,?,?,?,?,?)",
                (pid, category, alias(collection), alias(label), png, int(time.time())),
            )

    def frames(self, pid, category, with_pixels=False):
        fields = "*" if with_pixels else "id, label, collection, created"
        return self.db.execute(
            f"SELECT {fields} FROM frames WHERE profile=? AND category=? ORDER BY id", (pid, category)
        ).fetchall()

    def remove_frame(self, pid, frame_id):
        with self.db:
            self.db.execute("DELETE FROM frames WHERE id=? AND profile=?", (frame_id, pid))
