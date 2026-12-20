"""Train only an offline screen-stage classifier from two or more recordings."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dropdesk.calibration import SCREENS
from dropdesk.capture import load_image, ordered_paths
from dropdesk.recordings import encode_frame
from dropdesk.stage_model import build


def directory_records(root):
    """Layout: recordings/<session>/<stage>/*.png"""
    if not root.is_dir():
        raise ValueError("Нет папки с записями")
    for group in sorted(root.iterdir()):
        if not group.is_dir():
            continue
        for stage in sorted(group.iterdir()):
            if not stage.is_dir():
                continue
            if stage.name not in SCREENS:
                raise ValueError(f"Неизвестный этап {stage.name}")
            for path in ordered_paths(stage):
                yield {"collection": group.name, "label": stage.name, "png": encode_frame(load_image(path))}


def database_records(database, profile):
    # No schema migration, recovery update, or writes to an open panel database.
    db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        for record in db.execute(
            """SELECT f.collection, f.label, f.png FROM frames f
                                JOIN profiles p ON f.profile=p.id
                                WHERE p.name=? AND f.category='stage' ORDER BY f.id""",
            (profile,),
        ):
            yield record
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Сравнить этапы интерфейса на разных записях")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--folder", type=Path, help="Папки сессия/этап/кадры")
    source.add_argument("--database", type=Path, help="Локальная база DropDesk XP")
    parser.add_argument("--profile", default="Основной", help="Псевдоним в базе")
    parser.add_argument("--holdout", required=True, help="Имя отдельной проверочной записи")
    parser.add_argument("--out", type=Path, required=True, help="Новый файл .onnx")
    args = parser.parse_args(argv)
    out = args.out
    stats = out.with_suffix(".json")
    if out.suffix.lower() != ".onnx" or out.exists() or stats.exists():
        parser.error("Выберите новое имя .onnx со свободным именем отчёта .json")
    records = (
        database_records(args.database, args.profile) if args.database else directory_records(args.folder)
    )
    try:
        raw, report = build(records, args.holdout)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as file:
            file.write(raw)
        with stats.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2, ensure_ascii=False)
        print(f"Проверено кадров {report['test_frames']}. Ошибок {len(report['errors'])}. Отчёт {stats}")
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
