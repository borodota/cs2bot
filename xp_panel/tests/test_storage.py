import json
import sqlite3
from datetime import datetime, timezone

import pytest

from dropdesk import demo
from dropdesk.domain import Limits, Mode, Reading, Stage
from dropdesk.storage import Ledger, week_start

NOW = int(datetime(2026, 1, 7, 1, tzinfo=timezone.utc).timestamp())


def test_boundary_exact_utc_and_custom():
    assert week_start(NOW) == NOW
    assert week_start(NOW - 1) == NOW - 604800
    assert week_start(NOW + 604799) == NOW
    sunday = int(datetime(2026, 1, 4, 0, tzinfo=timezone.utc).timestamp())
    assert week_start(NOW, 6, 0) == sunday
    with pytest.raises(ValueError):
        week_start(NOW, 0, 24)


def test_persistence_aliases_settings_and_profiles(tmp_path):
    p = tmp_path / "Проверка.sqlite3"
    db = Ledger(p)
    pid = db.add_profile("Gamer")
    with pytest.raises(sqlite3.IntegrityError):
        db.add_profile("gamer")
    for value in ("  ", "x" * 65, "\x00"):
        with pytest.raises(ValueError):
            db.add_profile(value)
    db.rename(pid, "Второй")
    db.save_calibration(pid, demo.calibration())
    db.set_limits(pid, Limits(goal=500, matches=5, minutes=60))
    db.set_option("warning_v1", "accepted")
    db.close()
    db = Ledger(p)
    try:
        assert db.profile(pid)["name"] == "Второй" and db.profile(pid)["goal"] == 500
        assert db.profile(1)["goal"] == 450 and db.calibration(1).width == 0
        assert db.calibration(pid).size == demo.calibration().size
        assert db.option("warning_v1") == "accepted"
    finally:
        db.close()


def test_import_only_alias_and_id_without_mutating_dropdesk(ledger, tmp_path):
    src = tmp_path / "state.json"
    records = [
        dict(id="76561197960265729", name="A", xp=1100, password="PRIVATE_FLAG"),
        dict(id="76561197960265730", name="A"),
        dict(id="0", name="invalid"),
        None,
        dict(id="76561197960265731", name=""),
    ]
    body = json.dumps(
        {"state": {"accounts": records, "settings": {"chatID": "PRIVATE_FLAG"}}, "telegram": "PRIVATE_FLAG"}
    ).encode()
    src.write_bytes(body)
    assert ledger.import_dropdesk(src) == 3 and ledger.import_dropdesk(src) == 0
    assert len(ledger.profiles()) == 4 and src.read_bytes() == body
    assert "PRIVATE_FLAG" not in "\n".join(ledger.db.iterdump())
    assert ledger.profile(2)["legacy_id"] == "76561197960265729"
    assert ledger.weekly(2)["xp"] == 0


def save_run(db, scenario, mode, now=NOW + 30, pid=1):
    flow = scenario(mode, Limits(matches=1))
    s = flow.session
    sid = db.begin(pid, s, "DM", now - 20)
    if mode == Mode.SNAPSHOTS:
        flow.start()
        s.measure_result()
        flow.wait(3)
        flow.send(Stage.MENU, Reading(11, 180))
    elif mode == Mode.TRAINING:
        flow.game()
    else:
        flow.complete()
    assert s.stage == Stage.STOPPED
    db.save(sid, s, now=now)
    db.save(sid, s, now=now + 3)
    assert len(db.matches(sid)) == 1
    return sid


@pytest.mark.parametrize("mode", list(Mode))
def test_isolated_sources(ledger, scenario, mode):
    sid = save_run(ledger, scenario, mode)
    week = ledger.weekly(1, NOW + 45)
    by_game = mode in (Mode.OBSERVE, Mode.SNAPSHOTS)
    assert week["xp"] == (480 if by_game else 0)
    assert week["matches"] == int(by_game) and week["promoted"] == by_game
    assert ledger.weekly(1, NOW + 604900)["xp"] == 0
    assert ledger.sessions(1)[0]["id"] == sid
    assert not ledger.events(1, True)


def test_duplicate_credit_and_exclusion(ledger, scenario):
    a = save_run(ledger, scenario, Mode.OBSERVE)
    b = save_run(ledger, scenario, Mode.SNAPSHOTS)
    other = ledger.add_profile("B")
    assert ledger.weekly(1, NOW + 90)["xp"] == 480
    assert ledger.weekly(other, NOW + 90)["xp"] == 0
    with pytest.raises(ValueError):
        ledger.exclude(other, a, True)
    ledger.exclude(1, a, True)
    assert ledger.weekly(1, NOW + 90)["xp"] == 480
    ledger.exclude(1, b, True)
    assert all(r["excluded"] for r in ledger.sessions(1))
    assert ledger.weekly(1, NOW + 90)["xp"] == 0
    ledger.exclude(1, a, False)
    assert ledger.weekly(1, NOW + 90)["xp"] == 480
    assert len(ledger.sessions(1)) == 2


def test_recovery_stops_without_inventing_results(tmp_path, scenario):
    p = tmp_path / "ledger.sqlite"
    db = Ledger(p)
    flow = scenario()
    sid = db.begin(1, flow.session, "test", NOW)
    flow.start()
    flow.send(Stage.PLAY)
    db.save(sid, flow.session, now=NOW + 2)
    db.close()
    db = Ledger(p)
    try:
        saved = db.sessions(1)[0]
        assert saved["stage"] == Stage.STOPPED and saved["ended"] is not None
        assert saved["initial"] == str(Reading(10, 4700))
        assert not db.matches(sid)
        assert len(db.events(1, True)) == 1
        db.save(sid, flow.complete(), now=NOW + 25)
        assert not db.matches(sid)
    finally:
        db.close()


def test_weekly_claim_only_by_user_and_stale_guard(ledger, scenario):
    save_run(ledger, scenario, Mode.OBSERVE)
    assert not ledger.weekly(1, NOW + 60)["claimed"]
    ledger.reward(1, NOW, now=NOW + 60)
    assert ledger.weekly(1, NOW + 60)["claimed"]
    assert not ledger.weekly(1, NOW + 604800)["claimed"]
    with pytest.raises(ValueError):
        ledger.reward(1, NOW, now=NOW + 604800)
    ledger.reward(1, NOW, False, NOW + 70)
    assert not ledger.weekly(1, NOW + 80)["claimed"]


def test_transaction_rolls_back_if_match_write_fails(ledger, scenario):
    flow = scenario()
    sid = ledger.begin(1, flow.session, "")
    ledger.db.execute("""CREATE TRIGGER fail_write BEFORE INSERT ON matches
                       BEGIN SELECT RAISE(FAIL,'test'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        ledger.save(sid, flow.complete())
    assert not ledger.matches(sid)
    assert ledger.sessions(1)[0]["stage"] == Stage.CHECK
    assert ledger.weekly(1)["xp"] == 0


def test_reviews_cap_and_per_profile_cleanup(ledger, scenario):
    flow = scenario()
    other = ledger.add_profile("Другой")
    sid = ledger.begin(1, flow.session, "")
    flow.wait(50)
    for n in range(52):
        ledger.save(sid, flow.session, f"review-{n}".encode())
        flow.session.resume()
        flow.wait(50)
    assert ledger.db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 50
    assert ledger.review(sid) == b"review-51"
    ledger.forget_reviews(other)
    assert ledger.review(sid)
    ledger.forget_reviews(1)
    assert not ledger.review(sid)
    assert ledger.events(1, True)


def test_only_explicitly_saved_images_survive(ledger):
    other = ledger.add_profile("Другая запись")
    ledger.add_frame(1, "stage", "set 1", "menu", b"fixture")
    ledger.add_frame(other, "route", "map", "point", b"other")
    saved = ledger.frames(1, "stage")[0]
    assert "png" not in saved.keys()
    ledger.remove_frame(other, saved["id"])
    assert ledger.frames(1, "stage", True)[0]["png"] == b"fixture"
    ledger.remove_frame(1, saved["id"])
    assert not ledger.frames(1, "stage") and ledger.frames(other, "route")
