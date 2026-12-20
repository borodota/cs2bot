import json

import cv2
import numpy as np
import onnx
import pytest

from dropdesk import demo
from dropdesk.recordings import best_match, compare, decode_frame, encode_frame
from dropdesk.stage_model import StageModel, build
from dropdesk.storage import Ledger
from tools.train_screen import main as train_screen


def samples():
    for recording in ("a", "b"):
        for kind in ("menu", "game"):
            image = demo.still(kind).copy()
            if recording == "b":
                cv2.circle(image, (730, 240), 16, (200, 140, 130), -1)
            yield dict(collection=recording, label=kind, png=encode_frame(image))


def test_feature_correspondence_and_low_detail_rejection():
    a = demo.still("menu")
    b = cv2.warpAffine(a, np.float32([[1, 0, 9], [0, 1, 7]]), (a.shape[1], a.shape[0]))
    match = compare(a, b)
    assert match.reliable and match.inliers > 12 and match.changed > 0
    blank = np.zeros_like(a)
    assert not compare(a, blank).reliable
    assert best_match(a, []) is None
    target = best_match(a, [dict(label="A", png=encode_frame(blank)), dict(label="B", png=encode_frame(a))])
    assert target.reliable and target.note == "B"
    with pytest.raises(ValueError):
        decode_frame(b"broken")


def test_screen_model_only_uses_other_recording_for_assessment(tmp_path):
    raw, report = build(samples(), "b")
    assert report["test_frames"] == report["train_frames"] == 2
    assert not report["errors"]
    model = StageModel(raw)
    assert model.predict(demo.still("game"))[0] == "game"
    assert model.predict(demo.still("menu"))[0] == "menu"
    with pytest.raises(ValueError):
        model.predict(np.zeros_like(demo.still("game")))
    with pytest.raises(FileNotFoundError):
        StageModel.open(tmp_path / "absent.onnx")
    with pytest.raises(ValueError):
        StageModel(bytes(257000))
    foreign = onnx.load_model_from_string(raw)
    foreign.graph.node[0].op_type = "Add"
    with pytest.raises(ValueError, match="модели экранов"):
        StageModel(foreign.SerializeToString())


def test_no_identical_frames_in_both_sets():
    rows = list(samples())
    with pytest.raises(ValueError):
        build([], "b")
    with pytest.raises(ValueError):
        build(rows[:2], "b")
    with pytest.raises(ValueError):
        build(rows, "no such group")
    rows[2]["png"] = rows[0]["png"]
    with pytest.raises(ValueError, match="обе выборки"):
        build(rows, "b")


def test_labeled_holdout_errors_reported():
    rows = list(samples())
    rows[2]["label"], rows[3]["label"] = rows[3]["label"], rows[2]["label"]
    _, stats = build(rows, "b")
    assert len(stats["errors"]) == 2 and stats["accuracy"] == 0


def test_training_script_with_files_and_read_only_db(tmp_path):
    root = tmp_path / "frames"
    base = tmp_path / "panel.sqlite"
    db = Ledger(base)
    try:
        for record in samples():
            folder = root / record["collection"] / record["label"]
            folder.mkdir(parents=True)
            (folder / "1.png").write_bytes(record["png"])
            db.add_frame(1, "stage", record["collection"], record["label"], record["png"])
    finally:
        db.close()
    original = base.read_bytes()
    for flag, path, name in (("--database", base, "fromdb"), ("--folder", root, "fromfolder")):
        target = tmp_path / (name + ".onnx")
        args = [flag, str(path), "--holdout", "b", "--out", str(target)]
        train_screen(args)
        assert not json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))["errors"]
        assert StageModel.open(target).predict(demo.still("menu"))[0] == "menu"
        with pytest.raises(SystemExit):
            train_screen(args)
    assert original == base.read_bytes()
