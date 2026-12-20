import pytest

from dropdesk.domain import Limits, Mode, Observation, Reading, Stage, difference
from dropdesk.session import HINT, TIMEOUT, Session


@pytest.mark.parametrize(
    "level,xp", [(0, 1), (41, 10), (10, -1), (40, 5000), (True, 50), (5, 3.8), (1, "8")]
)
def test_bad_readings(level, xp):
    with pytest.raises(ValueError):
        Reading(level, xp)


@pytest.mark.parametrize("args", [(0, 1, 1), (1, 201, 1), (1, 1, 1441), (200001, 1, 1), (False, 50, 45)])
def test_bad_limits(args):
    with pytest.raises(ValueError):
        Limits(*args)


def test_promotion_and_same_level_math():
    assert difference(Reading(10, 4700), Reading(11, 180)) == 480
    assert difference(Reading(10, 4700), Reading(10, 4890)) == 190
    assert difference(Reading(1, 4999), Reading(2, 0)) == 1
    assert difference(Reading(40, 4999), Reading(40, 4999)) == 0
    assert difference(Reading(1, 0), Reading(2, 100)) == 5100


@pytest.mark.parametrize("after", [Reading(10, 4699), Reading(9, 4900), Reading(12, 40), Reading(1, 400)])
def test_discrepancy_requires_review(scenario, after):
    flow = scenario()
    s = flow.game()
    flow.send(Stage.RESULT, after)
    assert s.stage == Stage.PAUSED and s.need_review and s.earned == 0
    with pytest.raises(ValueError):
        s.review(after)
    assert s.need_review
    s.review(Reading(11, 180))
    assert s.stage == Stage.STOPPED and s.earned == 480 and s.matches[0].manual
    with pytest.raises(ValueError):
        s.review(Reading(11, 180))


def test_full_trace_rejects_repeated_frames_and_stops_before_new_search(scenario):
    flow = scenario()
    s = flow.start()
    for stage in (
        Stage.SEARCH,
        Stage.ACCEPT,
        Stage.LOADING,
        Stage.PLAY,
        Stage.RESPAWN,
        Stage.PLAY,
        Stage.RESULT,
    ):
        flow.send(stage, n=2)
        assert s.stage != stage
        flow.send(stage, n=1)
        assert s.stage == stage
    flow.send(Stage.RESULT, Reading(10, 4720), n=4)
    assert s.stage == Stage.RESULT and not s.matches
    flow.wait(1)
    assert s.stage == Stage.XP
    flow.send(Stage.RESULT, Reading(11, 10), 2)
    flow.send(Stage.RESULT, Reading(11, 180), 2)
    assert not s.matches
    flow.send(Stage.RESULT, Reading(11, 180), 1)
    assert s.stage == Stage.STOPPED and s.remaining == 0
    events = s.events.copy()
    for stage in (Stage.RESULT, Stage.MENU, Stage.SEARCH, Stage.PLAY, Stage.RESULT):
        flow.send(stage, Reading(11, 180), n=12)
    assert s.earned == 480 and len(s.matches) == 1 and s.matches[0].promoted
    assert sum(e.stage == Stage.SEARCH for e in events) == 1
    assert s.events == events and events[-1].message == "Цель достигнута"


def test_repeated_or_old_sequence_id_never_counts_as_three_samples():
    s = Session(Mode.OBSERVE, Limits())
    for i, seq in enumerate((4, 4, 4, 4, 1, 3, 2, 5)):
        s.feed(Observation(seq, Stage.MENU, Reading(12, 54)), i * 0.33)
    assert s.initial is None and s.stage == Stage.CHECK
    s.feed(Observation(6, Stage.MENU, Reading(12, 54)), 3)
    assert s.initial == Reading(12, 54)


def test_result_needs_play_and_profile_ocr(scenario):
    flow = scenario()
    s = flow.start()
    flow.send(Stage.RESULT, Reading(11, 40), 5)
    assert not s.matches and s.last == s.initial
    flow.game()
    flow.send(Stage.RESULT, None, 5)
    assert not s.matches
    flow.send(Stage.MENU, Reading(11, 180))
    assert s.earned == 480


def test_replay_disagreement_unknown_and_manual_before(scenario):
    flow = scenario(Mode.REPLAY)
    s = flow.send(Stage.MENU, None, 22)
    assert s.stage == Stage.PAUSED and s.need_review
    s.review(Reading(10, 4700))
    assert s.stage == Stage.MENU
    flow.complete()
    assert s.earned == 480 and s.matches[0].manual


def test_no_gain_waits_for_animation_and_stops_with_both_values(scenario):
    flow = scenario()
    s = flow.game()
    flow.send(Stage.RESULT, s.initial, 6)
    assert s.stage == Stage.XP and not s.matches
    flow.send(Stage.RESULT, s.initial, 8)
    assert s.earned == 0 and len(s.matches) == 1 and s.stage == Stage.STOPPED
    assert s.events[-1].problem and s.events[-1].message.count(str(s.initial)) == 2


def test_missing_result_does_not_infer_match(scenario):
    flow = scenario()
    flow.start()
    s = flow.send(Stage.PLAY)
    flow.send(Stage.MENU, Reading(11, 10), n=22)
    assert s.stage == Stage.PAUSED and not s.need_review and not s.matches
    s.resume()
    assert s.stage == Stage.PLAY
    flow.send(Stage.RESULT)
    flow.wait(2.5)
    flow.send(Stage.MENU, Reading(11, 180))
    assert s.earned == 480


def test_only_new_game_can_arm_next_result(scenario):
    flow = scenario(limits=Limits(goal=5000, matches=2))
    s = flow.complete()
    assert s.stage == Stage.NEXT
    flow.send(Stage.RESULT, Reading(11, 180), n=50)
    assert len(s.matches) == 1
    flow.complete(Reading(11, 300))
    assert s.stage == Stage.STOPPED and "лимит матчей" in s.events[-1].message
    assert s.earned == 600 and s.remaining == 4400


def test_time_limit_outside_and_during_match(scenario):
    limits = Limits(4500, 9, 1)
    early = scenario(limits=limits)
    early.start()
    assert early.wait(60).stage == Stage.STOPPED
    flow = scenario(limits=limits)
    s = flow.start()
    flow.send(Stage.PLAY)
    flow.wait(60)
    assert s.stage == Stage.PLAY and s.finish_after
    flow.send(Stage.RESULT)
    flow.wait(2.1)
    flow.send(Stage.MENU, Reading(11, 100))
    assert s.stage == Stage.STOPPED and s.earned == 400 and "истекло" in s.events[-1].message


def test_finish_after_or_cancel(scenario):
    flow = scenario(limits=Limits(goal=5000))
    s = flow.start()
    s.request_finish()
    assert not s.active
    flow = scenario(limits=Limits(goal=5000))
    s = flow.game()
    s.request_finish()
    assert s.active and s.finish_after
    flow.send(Stage.RESULT, Reading(11, 180))
    assert s.stage == Stage.STOPPED and s.earned == 480


def test_pause_discards_evidence_and_stop_is_final(scenario):
    flow = scenario()
    s = flow.send(Stage.MENU, Reading(10, 4700), 2)
    s.pause()
    old = s.elapsed
    flow.send(Stage.MENU, Reading(10, 4700))
    assert s.elapsed == old and not s.initial
    s.resume()
    flow.send(Stage.MENU, Reading(10, 4700), 1)
    assert not s.initial
    s.stop("F8")
    s.resume()
    flow.send(Stage.PLAY)
    s.stop("другой стоп")
    assert s.stage == Stage.STOPPED and s.events[-1].message == "F8"


def test_training_does_not_read_profile_or_reward(scenario):
    flow = scenario(mode=Mode.TRAINING, limits=Limits(matches=1))
    s = flow.game()
    assert s.stage == Stage.STOPPED and len(s.matches) == 1 and not s.matches[0].promoted
    assert s.earned == 0 and s.initial is None and s.last is None


def test_unknown_screens_and_deadlines(scenario):
    flow = scenario()
    assert flow.send(None, None, n=21).stage == Stage.PAUSED
    s = flow.session
    assert s.need_review
    s.resume()
    assert s.active
    flow.wait(45.1)
    assert s.need_review and not s.initial
    assert set(TIMEOUT) == set(HINT) == set(Stage) - {Stage.PAUSED, Stage.STOPPED}


def test_two_bursts_no_capture_between_them(scenario):
    flow = scenario(Mode.SNAPSHOTS)
    s = flow.start()
    assert s.waiting_for_result
    flow.wait(700)
    flow.send(Stage.RESULT, Reading(11, 100), 12)
    flow.send(Stage.MENU, Reading(11, 100), 12)
    assert s.waiting_for_result and not s.matches
    s.pause()
    s.resume()
    assert s.waiting_for_result
    s.measure_result()
    assert s.stage == Stage.XP
    flow.send(Stage.MENU, Reading(11, 10), 4)
    assert not s.matches
    flow.send(Stage.RESULT, Reading(11, 12), 3)
    assert not s.matches
    flow.send(Stage.MENU, Reading(11, 180))
    assert s.earned == 480 and s.stage == Stage.STOPPED


def test_expired_two_bursts_stay_stopped(scenario):
    flow = scenario(Mode.SNAPSHOTS, Limits(minutes=1))
    s = flow.start()
    flow.wait(60)
    s.measure_result()
    assert s.stage == Stage.STOPPED and not s.earned


def test_goal_is_remainder_to_rank_and_persisted(ledger):
    s = Session(Mode.OBSERVE, Limits(goal=5000), until_rank=True)
    sid = ledger.begin(1, s, "")
    for n in range(3):
        s.feed(Observation(n, Stage.MENU, Reading(10, 4700)), n)
    ledger.save(sid, s)
    assert s.remaining == 300 and ledger.sessions(1)[0]["goal"] == 300
    for i, stage in enumerate([Stage.PLAY] * 3 + [Stage.RESULT] * 9, 3):
        s.feed(Observation(i, stage, Reading(11, 180)), i)
    assert s.earned == 480 and s.stage == Stage.STOPPED
