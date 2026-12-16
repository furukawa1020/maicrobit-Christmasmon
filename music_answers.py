"""鼻歌の表示に使う音名や演奏時間に関する質問。音声は再生しない。"""

from math import log2
import re


_NAMES = ("ド", "ド♯", "レ", "レ♯", "ミ", "ファ", "ファ♯", "ソ", "ソ♯", "ラ", "ラ♯", "シ")
_NOTES = dict(zip(("ド", "レ", "ミ", "ファ", "ソ", "ラ", "シ"), (0, 2, 4, 5, 7, 9, 11)))
_NOTES.update(zip("CDEFGAB", tuple(_NOTES.values())))


def _name(midi):
    return _NAMES[midi % 12] + str(midi // 12 - 1)


def pitch_reply(key):
    """The board uses A4 = 440 Hz. Show the nearest note and signed detuning."""
    match = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]+)?)(?:Hz|ヘルツ)(?:の音)?は?"
                         r"(?:何の音|なんの音|何の音程|どの音|音名は何)(?:ですか|かな)?", key, re.I)
    if match:
        hz = float(match[1])
        exact = 69 + 12 * log2(hz / 440) if hz > 0 else 0
        midi = round(exact)
        if not 12 <= midi <= 119:
            return "ド0からシ8までの音で聞いてね！"
        cents = round(100 * (exact - midi))
        if not cents:
            return f"ほぼ{_name(midi)}の音なのだ！"
        direction = "高い" if cents > 0 else "低い"
        return f"{_name(midi)}より約{abs(cents)}セント{direction}のだ。"

    note = re.fullmatch(r"(ド|レ|ミ|ファ|ソ|ラ|シ|[A-G])([♯#♭]|シャープ|フラット)?"
                        r"([0-9零一二三四五六七八九])は?(?:何|なん)(?:Hz|ヘルツ)(?:ですか|かな)?", key, re.I)
    if not note:
        return None
    name, sign, octave = note.groups()
    octave = int(octave) if octave.isdecimal() else "零一二三四五六七八九".index(octave)
    shift = -1 if sign in ("♭", "フラット") else int(bool(sign))
    midi = (octave + 1) * 12 + _NOTES[name.upper()] + shift
    if not 12 <= midi <= 119:
        return "ド0からシ8までの音で聞いてね！"
    hz = f"{440 * 2 ** ((midi - 69) / 12):.1f}".removesuffix(".0")
    return f"{_name(midi)}は約{hz}ヘルツなのだ。"
