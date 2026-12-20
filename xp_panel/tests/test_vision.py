from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from dropdesk import demo
from dropdesk.calibration import SCREENS, Box, Calibration
from dropdesk.capture import INTERVAL, load_image, ordered_paths, replay
from dropdesk.domain import Limits, Mode, Reading, Stage
from dropdesk.session import Session
from dropdesk.vision import Recognizer, TextReader, number, prepare, review_image


@pytest.mark.parametrize(
    "text,expected",
    [
        ("4700", 4700),
        (" 4 700 ", 4700),
        ("4,700", 4700),
        ("4.700", 4700),
        ("4 7 0 0", None),
        ("XP 10", None),
        ("780 / 5000", None),
        ("1/2", None),
        ("-10", None),
        ("?", None),
        ("5000", None),
        ("0", 0),
        ("1.77", None),
        ("4O", None),
        ("", None),
    ],
)
def test_numeric_crop_is_one_number(text, expected):
    assert number(text, 4999) == expected


def test_normalized_box_roundtrip_and_bounds():
    b = Box.from_pixels(10, 11, 45, 20, 90, 90)
    assert b.pixels(180, 180) == (20, 22, 90, 40)
    assert b.crop(np.zeros((180, 180, 3), np.uint8)).shape == (40, 90, 3)
    with pytest.raises(ValueError):
        Box(0.7, 0.5, 0.5, 0.1)
    with pytest.raises(ValueError):
        Box(0.3, 0.4, 0.01, 0.01).crop(np.zeros((20, 20, 3), np.uint8))


def test_no_guessed_regions_required_and_optional():
    cal = Calibration()
    assert cal.missing() == ["menu", "level", "xp", "game", "result"]
    assert cal.missing(training=True) == ["menu", "game", "result"]
    assert cal.missing(snapshots=True) == ["menu", "level", "xp"]
    assert not cal.templates and not cal.width
    with pytest.raises(ValueError, match="мало деталей"):
        cal.assign("menu", Box(0, 0, 0.4, 0.6), np.zeros((20, 20, 3), np.uint8))
    cal = Calibration.loads(demo.calibration().dumps())
    assert cal.size == (1120, 570)
    assert not cal.missing()
    cal.remove("end_xp")
    assert cal.missing() == ["end_xp"] and not cal.missing(snapshots=True)
    cal.remove("menu")
    assert "menu" in cal.missing() and "menu" not in cal.templates
    with pytest.raises(ValueError, match="изменился"):
        cal.bind_size((100, 100))


def test_only_unique_marker_is_a_recognized_stage():
    cal = demo.calibration()
    detector = Recognizer(cal)
    for k, stage in SCREENS.items():
        winner, scores = detector.classify(demo.still(k))
        assert winner == stage and scores[k] > 0.99
    black = np.zeros_like(demo.still("menu"))
    assert detector.classify(black)[0] is None
    assert prepare(black) is None
    cal.templates["result"] = cal.templates["menu"]
    assert Recognizer(cal).classify(demo.still("menu"))[0] is None


def test_diagnostics_and_real_local_tesseract_languages():
    cal = demo.calibration()
    reader = Recognizer(cal)
    try:
        for language in ("rus", "eng"):
            cal.language = language
            item = reader.analyze(demo.still("menu"), 0, diagnostic=True)
            assert item.evidence.reading == Reading(10, 4700)
            assert "menu" in item.text and item.text["xp"] == "4700"
        assert set(reader.reader.apis) == {"digits", "rus", "eng"}
        item = reader.analyze(demo.still("result", 11, 180), 1, training=True)
        assert not item.evidence.reading and item.text == {}
        assert item.evidence.screen == Stage.RESULT
    finally:
        reader.reader.close()


def test_zero_confidence_is_not_a_valid_reading():
    api = Mock()
    api.GetUTF8Text.return_value = "4000"
    api.MeanTextConf.return_value = 8
    reader = TextReader()
    reader.apis["digits"] = api
    assert reader.text(demo.still("menu")) == ""
    api.Clear.assert_called_once()
    reader.close()


def test_check_remaining_garbled_profile_and_non_profile_score():
    cal = demo.calibration()
    reader = Mock()
    detector = Recognizer(cal, reader)
    reader.text.side_effect = ["10", "4700", "301"]
    bad = detector.analyze(demo.still("menu"), 1)
    assert bad.evidence.reading is None and "5 000" in bad.detail
    reader.text.side_effect = ["!", "4820"]
    bad = detector.analyze(demo.still("menu"), 2)
    assert not bad.evidence.reading
    reader.text.reset_mock()
    item = detector.analyze(demo.still("game"), 3)
    reader.text.assert_not_called()
    assert item.evidence.reading is None
    crop = review_image(bad, cal)
    image = cv2.imdecode(np.frombuffer(crop, np.uint8), cv2.IMREAD_COLOR)
    assert image.shape[:2] == (110, 414 * 3)
    assert not review_image(bad, Calibration())
    for key in ("end_level", "end_xp", "end_left"):
        cal.remove(key)
    item = detector.analyze(demo.still("result"), 4)
    assert not item.evidence.reading and "профиль" in item.detail


def test_recorded_png_sequence_real_ocr_and_duplicate_result(tmp_path):
    folder = tmp_path / "Пробные кадры"
    folder.mkdir()
    for i, frame in enumerate(demo.demo_frames()):
        (folder / f"Фото{i}.png").write_bytes(cv2.imencode(".png", frame)[1].tobytes())
    assert ordered_paths(folder)[10].name == "Фото10.png"
    assert np.array_equal(next(replay(folder, start=10)), demo.still("accept"))
    s = Session(Mode.REPLAY, Limits(goal=450))
    rec = Recognizer(demo.calibration())
    try:
        for i, frame in enumerate(replay(folder)):
            packet = rec.analyze(frame, i)
            s.feed(packet.evidence, i * INTERVAL)
            s.feed(packet.evidence, i * INTERVAL)
        assert i == 54 and s.initial == Reading(10, 4700) and s.last == Reading(11, 180)
        assert s.stage == Stage.STOPPED and s.earned == 480 and not s.remaining
        assert len(s.matches) == 1 and not s.matches[0].manual
    finally:
        rec.reader.close()


def test_invalid_sources_do_not_become_observations(tmp_path):
    with pytest.raises(ValueError, match="нет изображений"):
        list(replay(tmp_path))
    path = tmp_path / "broken.png"
    path.write_bytes(b"not an image")
    with pytest.raises((OSError, ValueError)):
        load_image(path)
    with pytest.raises(ValueError):
        list(replay(tmp_path / "missing.mp4"))
    with pytest.raises(ValueError):
        load_image(tmp_path / "bad.txt")


def test_local_video_seeking_and_sampling(tmp_path):
    path = tmp_path / "short.avi"
    writer = cv2.VideoWriter(str(path), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"MJPG"), 12, (160, 100))
    assert writer.isOpened()
    try:
        for i in range(24):
            writer.write(np.full((100, 160, 3), 10 * i, np.uint8))
    finally:
        writer.release()
    frames = list(replay(path))
    assert len(frames) == 6
    assert abs(frames[2].mean() - 80) < 3
    assert np.array_equal(next(replay(path, 2)), frames[2])
