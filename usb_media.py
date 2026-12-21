"""Explicit USB playback actions. Board microphone samples are never saved."""

from contextlib import closing
import io
from math import gcd, isfinite
from pathlib import Path
import time
import wave

from board import Board, RAMP_SAMPLES, VOICE_BLOCKS, convert_voice


def _interval(total, rate, start, duration):
    if not isfinite(start) or not 0 <= start < total / rate:
        raise ValueError("開始位置は0秒以上でWAVの末尾より前にしてください。")
    first = round(start * rate)
    remaining = total - first
    if duration is None:
        count = remaining
    else:
        if not isfinite(duration) or not 0 < duration <= remaining / rate:
            raise ValueError("再生時間は正の秒数で、WAVの末尾を超えないようにしてください。")
        count = round(duration * rate)
    if not count:
        raise ValueError("選択区間にWAVの音声データがありません。")
    return first, count


def prepare_wav(path, *, start=0, duration=None, channel="mix"):
    """Convert integer PCM to the chat speaker format without removing rests."""
    pcm, _, _ = _convert_wav(path, start, duration, channel)
    return pcm


def _read_mono(path, start, duration, channel, *, microphone=False):
    import numpy as np

    try:
        with wave.open(str(path), "rb") as source:
            rate, channels = source.getframerate(), source.getnchannels()
            width = source.getsampwidth()
            if (width not in (2, 3, 4) or channels not in (1, 2)
                    or rate not in (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)):
                raise ValueError("8〜48kHzの16・24・32ビット整数PCMでモノラルまたはステレオWAVを指定してください。")
            first, count = _interval(source.getnframes(), rate, start, duration)
            if microphone and count > rate * 10:
                raise ValueError("音声認識の前処理は10秒以内の区間を選んでください。")
            capacity = (VOICE_BLOCKS * 1024 - 2 * RAMP_SAMPLES) * 384 // 125
            if count * 24000 > capacity * rate:
                raise ValueError("本体の再生上限を超えます。約12秒以内の区間を選んでください。")
            source.setpos(first)
            raw = source.readframes(count)
            if len(raw) != count * channels * width:
                raise ValueError("WAVの音声データが不足しています。")
    except (EOFError, wave.Error, RuntimeError) as exc:
        raise ValueError("PCM形式のWAVを読み取れません。") from exc
    if width == 4:
        samples = np.frombuffer(raw, "<i4").reshape(-1, channels) / 65536
    elif width == 3:
        # Sign-extend packed little-endian PCM24 before scaling. Keep the
        # low byte as a fraction until after mixing and resampling.
        packed = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        value = packed @ np.array([1, 256, 65536], dtype=np.int32)
        samples = ((value ^ 0x800000) - 0x800000).reshape(-1, channels) / 256
    else:
        samples = np.frombuffer(raw, "<i2").reshape(-1, channels)
    warning = ""
    if channel in ("mix", "auto"):
        mono = samples.mean(axis=1)
        if channels == 2:
            # A mix at least 20 dB below *both* individual tracks (after
            # removing DC) suggests cancellation rather than quiet speech.
            levels = np.std(samples, axis=0)
            quieter = levels.min()
            cancelled = quieter > 0 and np.std(mono) <= .1 * quieter
            if channel == "auto" and (cancelled or levels.max() > 10 * quieter):
                index = levels.argmax()
                mono = samples[:, index].astype(float)
                reason = "左右が打ち消し合う" if cancelled else "左右の音量差が大きい"
                warning = f"{reason}ため、{'左右'[index]}を自動選択しました。"
            elif cancelled:
                warning = ("左右の音が打ち消し合っています。"
                           "--channel left または --channel right で片側を確認してください。")
    elif channels == 2 and channel in ("left", "right"):
        mono = samples[:, 0 if channel == "left" else 1].astype(float)
    else:
        raise ValueError("mix または auto、ステレオWAVなら left や right も指定できます。")
    return rate, mono, warning


def microphone_input(path, start=0, duration=None, channel="mix"):
    """Return the selected WAV interval as 8 kHz µ-law bytes and a mix warning."""
    import numpy as np
    from scipy.signal import resample_poly
    from audio_check import _compress

    rate, mono, warning = _read_mono(path, start, duration, channel, microphone=True)
    signal = resample_poly(mono, 8000, rate)
    wire = bytes(_compress(int(s)) for s in np.clip(np.rint(signal), -32768, 32767))
    return wire, warning


def _level_report(wire):
    """Compare quiet and loud 20 ms blocks after simulated microphone transfer."""
    import numpy as np
    from hearing import _ULAW

    n = len(wire) // 160
    if n < 2:
        return "音量の比較には40ミリ秒以上の入力が必要です。"
    pcm = _ULAW[np.frombuffer(wire, np.uint8, count=n*160)].reshape(n, 160)
    levels = np.std(pcm, axis=1)
    if not levels.max():
        return "各区間は無音または一定値です。"
    low, high = np.percentile(levels, [10, 98], method="nearest")

    def label(level):
        return f"{20*np.log10(level/32768):.1f}dBFS" if level else "無音"

    difference = f"、差 {20*np.log10(high/low):.1f}dB" if low else ""
    return (f"20ミリ秒単位の実効値は下位10%点 {label(low)}、"
            f"上位2%点 {label(high)}{difference}。")


def _spectrum_report(wire):
    """Average overlapping 100 ms spectra on the simulated 8 kHz link."""
    import numpy as np
    from hearing import _ULAW

    if len(wire) < 800:
        return ""
    pcm = _ULAW[np.frombuffer(wire, np.uint8)]
    frames = np.lib.stride_tricks.sliding_window_view(pcm, 800)[::400]
    windowed = (frames - frames.mean(axis=1, keepdims=True)) * np.hanning(800)
    power = (abs(np.fft.rfft(windowed, axis=1))**2).sum(axis=0)
    total = power[1:].sum()
    if not total:
        return ""
    low, speech = power[1:8].sum()/total, power[8:341].sum()/total
    report = f"帯域別の電力比は10〜70Hz {low:.0%}、80〜3400Hz {speech:.0%}。"
    if low >= .6:
        report += "低音が強いため、机の振動や電源のハムを確認してください。"
    return report


def _mic_edges(wire):
    """Check the first and last 60 ms before any trimming or level changes."""
    import numpy as np
    from hearing import _ULAW

    if len(wire) < 960:
        return ""
    pcm = _ULAW[np.frombuffer(wire, np.uint8)]
    sides = [side for side, edge in (("冒頭", pcm[:480]), ("末尾", pcm[-480:]))
             if np.all(np.std(edge.reshape(3, 160), axis=1) >= 70)]
    if sides:
        return f"{'と'.join(sides)}まで音が続いています。言葉が切れた場合は録音に余白を加えてください。"
    return ""


def _transcript_key(text):
    import re
    import unicodedata
    text = unicodedata.normalize("NFKC", text)
    # Keep a numeric decimal point and signs when judging spoken quantities.
    text = re.sub(r"[\s、。!?]+|(?<!\d)[.,]|[.,](?!\d)", "", text)
    return "".join(chr(ord(ch)-96) if "ァ" <= ch <= "ヶ" else ch for ch in text)


def check_microphone_wav(path, *, start=0, duration=None, channel="mix", preview=None,
                         transcribe=False, expect=None):
    """Simulate the microphone link. Load Whisper only for explicit requests."""
    from hearing import _prepare, _sustained_clipping

    if expect is not None and not _transcript_key(expect):
        raise ValueError("期待する言葉を --expect で指定してください。")
    wire, warning = microphone_input(path, start, duration, channel)
    pcm = _prepare(wire)
    clipped = _sustained_clipping(wire)
    summary = (f"マイクの転送を模擬しました。入力 {len(wire) / 8000:.2f} 秒、"
               f"認識に渡せる区間 {0 if pcm is None else len(pcm) / 16000:.2f} 秒。"
               f"持続する音割れの兆候{'あり' if clipped else 'なし'}。")
    summary += _level_report(wire)
    summary += _mic_edges(wire)
    summary += _spectrum_report(wire)
    if pcm is None:
        summary += "声の区間を検出できません。声の前後を含めて確認してください。"
    elif preview is not None:
        target = Path(preview)
        _write_preview(target, 16000, pcm * 32768)
        summary += f"認識直前の音声を {target.name} に保存しました。"
    if (transcribe or expect is not None) and pcm is not None:
        from hearing import Hearing
        try:
            recognizer = Hearing()
            text = recognizer.transcribe(wire)
        except (OSError, RuntimeError) as exc:
            return False, summary + warning + f"ローカルの音声認識を確認できません。{exc}"
        if not text:
            return False, summary + warning + recognizer.last_hint
        summary += f"認識結果（{recognizer.model_name}）「{text}」"
        if expect is not None:
            if _transcript_key(expect) != _transcript_key(text):
                return False, summary + f" 期待した言葉「{expect}」と異なります。" + warning
            summary += " 期待した言葉と一致しました。"
    return pcm is not None and not clipped, summary + warning


def _convert_wav(path, start, duration, channel):
    import numpy as np
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    rate, mono, warning = _read_mono(path, start, duration, channel)
    if np.ptp(mono) == 0:
        raise ValueError("モノラルにすると無音または一定値です。" +
                         (warning or "別の区間かチャンネルを選んでください。"))
    # Compare the selected channel's original boundaries to silence. A
    # later resample/volume ramp can hide a cut in the middle of a word.
    edges = [side for side, value in (("始端", mono[0]), ("終端", mono[-1]))
             if abs(float(value)) >= 8192]
    if edges:
        warning += ("選択区間の" + "と".join(edges) +
                    "に大きな段差があります。--start や --duration で静かな位置に調整できます。")
    divisor = gcd(rate, 24000)
    converted = resample_poly(mono, 24000 // divisor, rate // divisor)
    if not np.any(np.abs(converted) >= 1):
        raise ValueError("モノラルにすると無音です。" + (warning or "別のWAVを指定してください。"))
    data = io.BytesIO()
    wavfile.write(data, 24000, np.clip(np.rint(converted), -32768, 32767).astype(np.int16))
    pcm = convert_voice(data.getvalue())
    if not pcm:
        raise ValueError("WAVが本体の再生上限を超えます。")
    # Exclude the PWM ramps and zero padding. Conversion to 7812.5 Hz
    # rounds the sample count up; the input already fits without trimming.
    count = (converted.size * 125 + 383) // 384
    signal = np.frombuffer(pcm, np.uint8, count=count, offset=RAMP_SAMPLES)
    if np.ptp(signal) == 0:
        raise ValueError("本体用に変換すると無音です。" + (warning or "音源の音量や周波数を確認してください。"))
    return pcm, signal, warning


def _save_new(target, data):
    # Another process may have created the target during conversion.
    output = target.open("xb")
    try:
        with output:
            output.write(data)
    except OSError:
        target.unlink(missing_ok=True)
        raise


def _write_preview(target, rate, pcm):
    import numpy as np
    from scipy.io import wavfile

    if target.suffix.lower() != ".wav" or target.exists() or not target.parent.is_dir():
        raise ValueError("試聴用WAVには、保存先にまだない .wav のファイル名を指定してください。")
    data = io.BytesIO()
    wavfile.write(data, rate, np.clip(np.rint(pcm), -32768, 32767).astype(np.int16))
    _save_new(target, data.getvalue())


def check_wav(path, *, start=0, duration=None, channel="mix", preview=None):
    """Run the same conversion as playback, with no port discovery or device I/O."""
    pcm, signal, warning = _convert_wav(path, start, duration, channel)
    summary = (f"USB再生用に変換しました。転送量 {len(pcm) // 1024}/{VOICE_BLOCKS} ブロック、"
               f"本体での再生時間は約 {len(pcm) / 7812.5:.2f} 秒です（末尾の余白を含みます）。")
    if preview is not None:
        from scipy.signal import resample_poly
        target = Path(preview)
        # 7812.5 Hz cannot be represented in a PCM WAV header. Convert the
        # actual quantized samples back to 24 kHz without rounding the clock.
        output = resample_poly((signal.astype(float) - 128) * 256, 384, 125)
        _write_preview(target, 24000, output)
        summary += f"試聴用の {target.name} を保存しました。本体スピーカーの特性は含みません。"
    return summary + warning


def wait_for(board, predicate, seconds, message):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        frame = board.read()
        if frame and predicate(frame):
            return frame
    raise TimeoutError(message)


def ready(board):
    return wait_for(board, lambda f: not (f.playing or f.tune or f.flags & (8 | 16)), 5,
                    "本体の再生や聞き取りが終わってから試してください。")


def play_file(port, path, *, start=0, duration=None, channel="mix"):
    pcm = prepare_wav(path, start=start, duration=duration, channel=channel)
    with closing(Board(port)) as board:
        previous = ready(board)
        board.send_voice(pcm)
        wait_for(board, lambda f: f.done != previous.done and not f.playing,
                 len(pcm) / 7812.5 + 2, "音声転送後に再生完了を確認できませんでした。")
    return True, "本体のスピーカーでWAVを再生しました。"


def replay_midi(port, path):
    from score import midi_file

    target = Path(path)
    if target.suffix.lower() not in (".mid", ".midi"):
        raise ValueError("保存するMIDIのファイル名を .mid または .midi で指定してください。")
    return _save_replay(port, target, midi_file)


def replay_wav(port, path):
    from score_wav import render_wav

    target = Path(path)
    if target.suffix.lower() != ".wav":
        raise ValueError("鼻歌の保存先を .wav で指定してください。")
    return _save_replay(port, target, render_wav)


def replay_csv(port, path):
    from score import csv_file

    target = Path(path)
    if target.suffix.lower() != ".csv":
        raise ValueError("鼻歌の保存先を .csv で指定してください。")
    return _save_replay(port, target, csv_file)


def _save_replay(port, target, encode):
    from score import original

    if target.exists() or not target.parent.is_dir():
        raise ValueError("保存先フォルダーにまだない新しいファイル名を指定してください。")
    with closing(Board(port)) as board:
        if not ready(board).has_score:
            raise ValueError("本体に保存された鼻歌がありません。先に鼻歌をまねさせてください。")
        board.replay_score()
        frame = wait_for(board, lambda f: f.tune and f.tune["phase"] == 2 and
                         not f.tune["diagnostic"] and f.tune["notes"], 2,
                         "再演の楽譜を受信できませんでした。")
        # TUN5 includes the complete original score on each singing frame.
        notes = original(frame.tune["notes"])
    _save_new(target, encode(notes))
    return True, f"本体の鼻歌 {len(notes)} 音を {target.name} に保存しました。"
