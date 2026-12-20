"""Portable working scores. A project contains only PC notes and arrangement settings."""

import csv
from io import StringIO
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from score import CANON_INTERVALS, CSV_HEADER, FPS, PPQ, name
from score_editor import FRAMES


LIMIT = 64 * 1024
DEFAULTS = dict(speed=100, key=0, grid=0, reverse=False, canon=False, chords=False,
                loop=False, click=False, swing=False, canon_beats=2, arpeggio=False, canon_interval=0,
                smooth=False, harmony=0, chord_beats=2, waltz=False)


def encode(notes, settings):
    project = dict(version=1, notes=notes, settings=settings)
    return json.dumps(project, ensure_ascii=False, indent=2).encode("utf-8")


def decode(data):
    if len(data) > LIMIT:
        raise ValueError("譜面ファイルが大きすぎます。")
    try:
        project = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("譜面ファイルを読み取れません。") from exc
    if (not isinstance(project, dict) or type(project.get("version")) is not int
            or project["version"] != 1):
        raise ValueError("対応していない形式です。")
    return validate_score(project.get("notes"), project.get("settings"))


def validate_score(notes, options):
    if not isinstance(notes, list) or not 1 <= len(notes) <= FRAMES:
        raise ValueError("音符の数を確認してください。")
    end = 0
    for i, note in enumerate(notes, 1):
        if not isinstance(note, list) or len(note) != 3 or not all(type(x) is int for x in note):
            raise ValueError(f"{i}音目の形式が正しくありません。")
        start, length, key = note
        if start < end or length < 1 or start+length > FRAMES or not 12 <= key <= 115:
            raise ValueError(f"{i}音目の位置・長さ・高さを確認してください。")
        end = start + length
    if not isinstance(options, dict) or not options.keys() <= DEFAULTS.keys():
        raise ValueError("アレンジ設定を読み取れません。")
    options = DEFAULTS | options
    if (any(type(options[k]) is not type(v) for k, v in DEFAULTS.items())
            or not 50 <= options["speed"] <= 150 or not -12 <= options["key"] <= 12
            or not 1 <= options["canon_beats"] <= 4
            or not 1 <= options["chord_beats"] <= 4
            or (options["waltz"] and (options["chord_beats"] != 3 or options["arpeggio"]
                                      or not options["chords"]))
            or options["canon_interval"] not in CANON_INTERVALS
            or options["harmony"] not in (-1, 0, 1) or (options["harmony"] and options["canon"])
            or ((options["arpeggio"] or options["smooth"]) and not options["chords"])
            or options["grid"] not in (0, PPQ//4, PPQ//2)):
        raise ValueError("アレンジ設定の値が範囲外です。")
    return tuple(map(tuple, notes)), options


def frame_number(value):
    # Accept the USB export and integers from spreadsheet tools, without rounding.
    if not re.fullmatch(r"[0-9]{1,5}(?:\.0{1,3})?", value):
        raise ValueError("時刻と長さはミリ秒単位の整数で指定してください。")
    frames, remainder = divmod(int(value.partition(".")[0]), 1000 // FPS)
    if remainder:
        raise ValueError("原譜の時刻と長さは20ミリ秒刻みです。")
    return frames


def read_csv(path):
    with path.open("rb") as source:
        data = source.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError("譜面ファイルが大きすぎます。")
    notes = []
    try:
        rows = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(rows, None) != list(CSV_HEADER):
            raise ValueError("原譜CSVの見出しを確認してください。")
        for row in rows:
            if len(row) != 5 or row[0] != "主旋律" or not re.fullmatch(r"[0-9]{1,3}", row[2]):
                raise ValueError(f"{rows.line_num}行目は原譜の主旋律ではありません。")
            key = int(row[2])
            if name(key) != row[1]:
                raise ValueError(f"{rows.line_num}行目の音名とMIDI番号が一致しません。")
            notes.append([frame_number(row[3]), frame_number(row[4]), key])
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("UTF-8の原譜CSVを指定してください。") from exc
    return validate_score(notes, DEFAULTS)


def read(path):
    with path.open("rb") as source:
        return decode(source.read(LIMIT+1))


def write(path, data):
    """Publish a complete file only after writing and closing it successfully."""
    path = Path(path)
    pending = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            if stream.write(data) != len(data):
                raise OSError("ファイルを最後まで書き込めませんでした。")
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
