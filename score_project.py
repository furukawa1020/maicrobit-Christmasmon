"""Portable working scores. A project contains only PC notes and arrangement settings."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from score import CANON_INTERVALS, PPQ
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
    notes = project.get("notes")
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
    options = project.get("settings")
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
