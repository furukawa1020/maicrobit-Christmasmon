"""鼻歌の表示に使う音名や演奏時間に関する質問。音声は再生しない。"""

from fractions import Fraction
from math import log2
import re

from spoken_input import spoken_numbers


_NAMES = ("ド", "ド♯", "レ", "レ♯", "ミ", "ファ", "ファ♯", "ソ", "ソ♯", "ラ", "ラ♯", "シ")
_NOTES = dict(zip(("ド", "レ", "ミ", "ファ", "ソ", "ラ", "シ"), (0, 2, 4, 5, 7, 9, 11)))
_NOTES.update(zip("CDEFGAB", tuple(_NOTES.values())))
_PITCH = r"(ド|レ|ミ|ファ|ソ|ラ|シ|[A-G])([♯#♭]|シャープ|フラット)?"
_NOTE = _PITCH + r"([0-9零一二三四五六七八九])"
_RANGE_HINT = "ド0からシ8までの音で聞いてね！"


def _name(midi):
    return _NAMES[midi % 12] + str(midi // 12 - 1)


def _midi(name, sign, octave):
    octave = int(octave) if octave.lstrip("-").isdecimal() else "零一二三四五六七八九".index(octave)
    shift = -1 if sign in ("♭", "フラット") else int(bool(sign))
    return (octave + 1) * 12 + _NOTES[name.upper()] + shift


def _hz(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def _note_number(key):
    label = r"(?:MIDI|ミディ)(?:の?ノート)?(?:番号|ナンバー)"
    match = re.fullmatch(rf"{label}([-−]?[0-9]{{1,4}})は?(?:何の音|なんの音|どの音|何の音名)"
                         r"(?:ですか|かな)?", key, re.I)
    if match:
        midi = int(match[1].replace("−", "-"))
    else:
        match = re.fullmatch(rf"{_PITCH}((?:-|−|マイナス)?[0-9]{{1,2}})の?{label}"
                             r"(?:は|を教えて|は?何番)?(?:かな|ですか)?", key, re.I)
        if not match:
            return None
        octave = match[3].replace("マイナス", "-").replace("−", "-")
        midi = _midi(match[1], match[2], octave)
    if not 0 <= midi <= 127:
        return "MIDIノート番号は0から127だよ。ドのマイナス1からソ9なのだ！"
    name = _name(midi).replace("-1", "マイナス1")
    return f"{name}はMIDIノート番号{midi}なのだ！"


def _triad(key):
    match = re.fullmatch(rf"{_NOTE}と{_NOTE}と{_NOTE}(?:は|で)?"
                         r"(?:何の|なんの|どんな)(?:コード|和音|3和音)(?:ですか|かな)?", key, re.I)
    if not match:
        return None
    notes = [_midi(*match.group(i, i + 1, i + 2)) for i in (1, 4, 7)]
    if not all(12 <= n <= 119 for n in notes):
        return _RANGE_HINT
    bass = min(notes)
    # Inversions depend on the sounding bass, not the order of the words.
    for root in {n % 12 for n in notes}:
        intervals = {(n - root) % 12 for n in notes}
        if intervals == {0, 4, 7}:
            quality = "長三和音"
        elif intervals == {0, 3, 7}:
            quality = "短三和音"
        else:
            continue
        low = (bass - root) % 12
        shape = {0: "基本形", 7: "第二転回形"}.get(low, "第一転回形")
        return f"{_NAMES[root]}を根音にした{quality}、{shape}なのだ！"
    return "その組み合わせは長三和音にも短三和音にもならないのだ。"


def _beat_frequency(key):
    frequency = r"([0-9]{1,6}(?:\.[0-9]{1,3})?)(?:Hz|ヘルツ)"
    pair = re.fullmatch(
        rf"{frequency}と{frequency}(?:の|を重ねた時の)(?:うなり|唸り)(?:の周期)?"
        r"(?:は|は何秒|を教えて|は毎秒何回|は何ヘルツ)?(?:ですか|かな)?", key, re.I)
    if not pair:
        return None
    a, b = map(Fraction, pair.groups())
    if not a or not b:
        return "二つとも0より大きい周波数で教えてね！"
    difference = abs(a-b)
    if not difference:
        return "同じ周波数なので、うなりはないのだ。"
    rate = f"{float(difference):.3f}".rstrip("0").rstrip(".")
    period = 1 / difference
    digits = 6 if period < Fraction(1, 100) else 3
    seconds = f"{float(period):.{digits}f}".rstrip("0").rstrip(".")
    approx = "約" if (period * 10**digits).denominator != 1 else ""
    return f"うなりは毎秒{rate}回、周期は{approx}{seconds}秒なのだ！"


def _scale(key):
    match = re.fullmatch(
        rf"{_NOTE}(?:からの?|の)(長音階|自然短音階|メジャースケール|ナチュラルマイナースケール)"
        r"(?:は|を?(?:教えて|読んで|聞かせて)|は何)?(?:ください|ですか|かな)?", key, re.I)
    if not match:
        return None
    root = _midi(*match.group(1, 2, 3))
    if not 12 <= root <= 119 - 12:
        return "1オクターブ上まで入るよう、ド0からシ7の音で始めてね！"
    major = match[4] in ("長音階", "メジャースケール")
    steps = (0, 2, 4, 5, 7, 9, 11, 12) if major else (0, 2, 3, 5, 7, 8, 10, 12)
    names = "、".join(_name(root + step) for step in steps)
    return f"譜面の音名なら、{names}なのだ！"


def pitch_reply(key):
    """The board uses A4 = 440 Hz. Show the nearest note and signed detuning."""
    normalized = spoken_numbers(key)
    identified = (_note_number(normalized) or _triad(normalized)
                  or _beat_frequency(normalized) or _scale(normalized))
    if identified:
        return identified
    tuning = re.fullmatch(
        rf"([0-9]{{1,6}}(?:\.[0-9]+)?)(?:Hz|ヘルツ)(?:の音)?は{_NOTE}(?:から|と)"
        r"(?:何|なん)セント(?:ずれてる|ずれている|違う|違いますか)?(?:の|かな|ですか)?",
        normalized, re.I)
    if tuning:
        hz = float(tuning[1])
        midi = _midi(*tuning.group(2, 3, 4))
        if not 12 <= midi <= 119:
            return _RANGE_HINT
        if hz <= 0:
            return "周波数は0より大きい数で教えてね！"
        # Keep the target fixed even outside its nearest-note interval.
        cents = round(1200 * log2(hz / _hz(midi)))
        if not cents:
            return f"目標の{_name(midi)}とほぼ同じ高さなのだ！"
        direction = "高い" if cents > 0 else "低い"
        return f"{_name(midi)}より約{abs(cents)}セント{direction}のだ。"

    transpose = re.fullmatch(
        rf"{_NOTE}を([0-9]{{1,3}})?半音(?:だけ)?(上げ|下げ)(?:ると|たら)"
        r"(?:何の音|なんの音|どの音|何になる|何)(?:ですか|かな|になる)?",
        normalized, re.I)
    if transpose:
        start = _midi(*transpose.group(1, 2, 3))
        steps = int(transpose[4] or 1)
        target = start + (steps if transpose[5] == "上げ" else -steps)
        if not (12 <= start <= 119 and 12 <= target <= 119):
            return _RANGE_HINT
        return f"移調すると{_name(target)}なのだ！"

    match = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]+)?)(?:Hz|ヘルツ)(?:の音)?は?"
                         r"(?:何の音|なんの音|何の音程|どの音|音名は何)(?:ですか|かな)?", normalized, re.I)
    if match:
        hz = float(match[1])
        exact = 69 + 12 * log2(hz / 440) if hz > 0 else 0
        midi = round(exact)
        if not 12 <= midi <= 119:
            return _RANGE_HINT
        cents = round(100 * (exact - midi))
        if not cents:
            return f"ほぼ{_name(midi)}の音なのだ！"
        direction = "高い" if cents > 0 else "低い"
        return f"{_name(midi)}より約{abs(cents)}セント{direction}のだ。"

    interval = re.fullmatch(
        rf"{_NOTE}(から|と){_NOTE}(?:まで|の差)?は?(?:何|なん)半音"
        r"(?:違う|離れている|離れてる)?(?:ですか|かな|の)?", key, re.I)
    if interval:
        first = _midi(*interval.group(1, 2, 3))
        second = _midi(*interval.group(5, 6, 7))
        if not (12 <= first <= 119 and 12 <= second <= 119):
            return _RANGE_HINT
        delta = second - first
        if not delta:
            return "同じ高さだよ。差は0半音なのだ！"
        if interval[4] == "と":
            return f"二つの音の差は{abs(delta)}半音なのだ。"
        direction = "上がる" if delta > 0 else "下がる"
        return f"{abs(delta)}半音{direction}のだ！"

    note = re.fullmatch(rf"{_NOTE}は?(?:何|なん)(?:Hz|ヘルツ)(?:ですか|かな)?", key, re.I)
    if not note:
        return None
    midi = _midi(*note.groups())
    if not 12 <= midi <= 119:
        return _RANGE_HINT
    hz = f"{_hz(midi):.1f}".removesuffix(".0")
    return f"{_name(midi)}は約{hz}ヘルツなのだ。"


_METER = r"(?:([0-9]+)分の([0-9]+)|([0-9]+)(?:/([0-9]+))?)拍子"
_NOTE_VALUE = (r"(付点)?(全|[0-9]{1,2}分)音符"
               r"((?:の)?3連符(?:の)?(?:1音|1つ|ひとつ|一つ)(?:分)?)?")


def _note_quarters(dotted, value, triplet):
    divisor = 1 if value == "全" else int(value[:-1])
    if divisor not in (1, 2, 4, 8, 16, 32, 64):
        return None
    quarters = Fraction(4, divisor)
    if dotted:
        quarters *= Fraction(3, 2)
    if triplet:
        quarters *= Fraction(2, 3)
    return quarters


def _notes_per_bar(key):
    match = re.fullmatch(
        rf"{_METER}(?:の|で)?1小節(?:には?|は){_NOTE_VALUE}(?:は|が)?"
        r"(?:何個|いくつ|何つ)(?:入る|並ぶ|入りますか|ですか|かな)?", key)
    if not match:
        return None
    bar = _quarter_count(1, *match.group(1, 2, 3, 4))
    note = _note_quarters(*match.group(5, 6, 7))
    if not bar or not note:
        return "拍子と音符の長さを確かめてね！"
    count, left = divmod(bar, note)
    if not left:
        return f"1小節に{count}個ぴったり入るのだ！"
    rest = str(left.numerator) if left.denominator == 1 else f"{left.denominator}分の{left.numerator}"
    return f"{count}個入って、四分音符{rest}個分が残るのだ。"


def _tempo_target(key):
    match = re.fullmatch(
        rf"{_METER}(?:で|の)?([0-9]{{1,4}})小節を([0-9]{{1,5}}(?:\.[0-9]{{1,3}})?)秒で"
        r"(?:弾く|演奏する|歌う|終える)(?:には|なら)(?:何BPM|テンポは?(?:いくつ|どれくらい))"
        r"(?:かな|ですか)?", key, re.I)
    if not match:
        return None
    bottom, top, beats, unit, bars, seconds = match.groups()
    quarters = _quarter_count(int(bars), bottom, top, beats, unit)
    length = Fraction(seconds)
    if not quarters or not length:
        return "拍子と小節数、秒数をもう一度確かめてね！"
    bpm = 60 * quarters / length
    if not 1 <= bpm <= 999:
        return "テンポが1から999の範囲を外れるのだ。秒数を変えてみてね！"
    value = f"{float(bpm):.2f}".rstrip("0").rstrip(".")
    approx = "" if (bpm * 100).denominator == 1 else "約"
    return f"四分音符を一拍とすると、{approx}{value}BPMなのだ！"


def duration_turn(key, pending=None):
    """Return the spoken answer and, only if needed, the tempo and bar count."""
    # Always count BPM in quarter notes. Japanese says 4分の3 where a
    # score shows 3/4. Cancelling fractions keeps exact answers exact.
    key = spoken_numbers(key)
    target = _tempo_target(key) or _notes_per_bar(key)
    if target:
        return target, None
    followup = pending and re.fullmatch(
        rf"(?:拍子は)?{_METER}(?:で|だよ|です|だね|でお願い)?", key)
    if followup:
        bpm, measures = pending
        return _duration(bpm, measures, *followup.groups()), None
    match = re.fullmatch(
        r"(?:(?:BPM|テンポ)([0-9]{1,4})|([0-9]{1,4})BPM)(?:で|の|なら)?"
        rf"(?:1拍|{_NOTE_VALUE}|(?:{_METER}(?:で|を|の)?)?"
        r"([0-9]{1,4})小節)(?:は|だと|演奏すると|弾くと|なら)?(?:何秒|なんびょう)(?:ですか|かな)?",
        key, re.I)
    if not match:
        return None, None
    before, after, dotted, value, triplet, bottom, top, beats, unit, bars = match.groups()
    bpm, measures = int(before or after), int(bars or 1)
    if not 1 <= bpm <= 999:
        return "テンポは1から999の間で教えてね！", None
    if value:
        quarters = _note_quarters(dotted, value, triplet)
        if not quarters:
            return "音符の長さを確かめてね。八分音符みたいに聞いてね！", None
        return _seconds_reply(60 * quarters / bpm), None
    if bars and measures and not (beats or top):
        return "何拍子かな？「4拍子」みたいに教えてね！", (bpm, measures)
    return _duration(bpm, measures, bottom, top, beats, unit), None


def duration_reply(key):
    """Answer one standalone question without remembering a follow-up."""
    return duration_turn(key)[0]


def _quarter_count(measures, bottom, top, beats, unit):
    count, denominator = int(top or beats or 1), int(bottom or unit or 4)
    if not 1 <= count <= 32 or denominator not in (1, 2, 4, 8, 16, 32) or not measures:
        return None
    return Fraction(4 * count * measures, denominator)


def _duration(bpm, measures, bottom, top, beats, unit):
    quarters = _quarter_count(measures, bottom, top, beats, unit)
    if not quarters:
        return "拍子と小節数をもう一度確かめてね！"
    return _seconds_reply(60 * quarters / bpm)


def _seconds_reply(seconds):
    approx = "" if (seconds * 1000).denominator == 1 else "約"
    value = f"{float(seconds):.3f}".rstrip("0").rstrip(".")
    return f"四分音符を一拍とすると、{approx}{value}秒なのだ！"
