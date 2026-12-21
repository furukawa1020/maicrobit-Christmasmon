"""USB入力を模擬して、発表用のセリフをローカルのWhisperで一括検査します。

台本はUTF-8のCSV。先頭行は wav,expect で、録音の場所は台本からの相対パスです。
同じ行で別の表記も許可するには、末尾に alias 列を必要な数だけ追加します。
例
    wav,expect,alias
    voices/hello.wav,メリークリスマス 僕は妖精 サンタもんなのだ,メリークリスマス ぼくは妖精 サンタもんなのだ
    voices/calm.wav,もう 仲直りなのだ,
"""

import argparse
import csv
import math
import time
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from hearing import Hearing
from usb_media import _transcript_key, microphone_input


def edit_distance(a, b):
    """Count substitutions, deletions and insertions in two normalised strings."""
    if len(b) > len(a):
        a, b = b, a
    previous = list(range(len(b)+1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(previous[j]+1, current[-1]+1, previous[j-1]+(left != right)))
        previous = current
    return previous[-1]


@dataclass(frozen=True)
class Take:
    line: int
    expected: tuple[str, ...]
    text: str
    error: str = ""
    elapsed_ms: float | None = None
    max_ms: float | None = None

    @cached_property
    def closest(self):
        actual = _transcript_key(self.text)
        # Prefer the primary spelling when two alternatives cost the same.
        def measure(word):
            expected = _transcript_key(word)
            return edit_distance(expected, actual), len(expected), word

        return min(map(measure, self.expected), key=lambda score: score[0])

    @property
    def late(self):
        return self.max_ms is not None and self.elapsed_ms is not None and self.elapsed_ms > self.max_ms

    @property
    def passed(self):
        return not self.error and self.closest[0] == 0 and not self.late


def read_script(path):
    cases = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        header = next(rows, [])
        if header[:2] != ["wav", "expect"] or any(h != "alias" for h in header[2:]):
            raise ValueError("台本の先頭行は wav,expect にしてください。末尾に alias 列も指定できます。")
        for row in rows:
            if not row:
                continue
            if not 2 <= len(row) <= len(header) or not _transcript_key(row[1]):
                raise ValueError(f"台本の{rows.line_num}行目にWAVと正解を記入してください。")
            alternatives = tuple(word.strip() for word in row[1:] if word.strip())
            if any(not _transcript_key(word) for word in alternatives):
                raise ValueError(f"台本の{rows.line_num}行目に有効な別表記を指定してください。")
            wav = Path(row[0].strip())
            if wav.suffix.lower() != ".wav" or str(wav).startswith(("//", "\\\\")):
                raise ValueError(f"台本の{rows.line_num}行目にローカルのWAVを指定してください。")
            cases.append((rows.line_num, path.parent / wav, alternatives))
    if not cases:
        raise ValueError("台本に録音がありません。")
    return cases


def rehearse(cases, recognizer, max_ms=None):
    for line, wav, expected in cases:
        try:
            wire, _ = microphone_input(wav)
        except (ValueError, OSError):
            yield Take(line, expected, "", "音源を読み込めません")
            continue
        try:
            start = time.perf_counter_ns()
            text = recognizer.transcribe(wire)
            elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
        except (RuntimeError, OSError):
            yield Take(line, expected, "", "認識に失敗しました")
            continue
        yield Take(line, expected, text, elapsed_ms=elapsed_ms, max_ms=max_ms)


def describe(takes):
    lines = []
    edits = characters = 0
    for take in takes:
        errors, size, reference = take.closest
        result = take.error or ("不一致" if errors else "一致")
        if take.late:
            result += f"（時間超過、上限{take.max_ms:g}ms）"
        if not take.error:
            edits += errors
            characters += size
        detail = "" if take.error else f"　文字誤り率 {errors/size:.1%}"
        if take.elapsed_ms is not None:
            detail += f"　認識 {take.elapsed_ms:.1f}ms"
        lines.append(f"{take.line}行目　{result}　正解「{reference}」　認識「{take.text}」{detail}")
    lines.append(f"合格 {sum(t.passed for t in takes)}/{len(takes)} 件")
    if characters:
        lines.append(f"全体の文字誤り率（処理失敗を除く） {edits/characters:.1%}（{edits}/{characters}）")
    durations = [t.elapsed_ms for t in takes if t.elapsed_ms is not None]
    if durations:
        mean = sum(durations) / len(durations)
        lines.append(f"認識のみの平均 {mean:.1f}ms、最長 {max(durations):.1f}ms")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("script", type=Path, help="録音と正解を並べた台本CSV")
    parser.add_argument("--max-ms", type=float, metavar="ミリ秒",
                        help="モデル起動とWAV読込を除いた認識時間が上限を超えたら不合格")
    args = parser.parse_args(argv)
    if args.max_ms is not None and (not math.isfinite(args.max_ms) or args.max_ms <= 0):
        parser.error("--max-ms には正の有限なミリ秒数を指定してください。")
    try:
        cases = read_script(args.script)
        takes = list(rehearse(cases, Hearing(), args.max_ms))
    except (csv.Error, ValueError, ImportError, OSError, RuntimeError) as exc:
        print(f"リハーサルを開始できません。{exc}")
        return 2
    print(describe(takes))
    return 0 if all(t.passed for t in takes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
