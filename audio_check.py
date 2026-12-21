"""Exercise both directions of the PC's audio path using memory-only test signals."""

import io
import math
import struct


def signal_problem(blocks):
    """Inspect PCM16 little-endian blocks; count peak runs across block boundaries."""
    # Catch a silent or constant signal and flat-topped peaks. A single peak is OK.
    first = None
    changed = False
    clipped = 0
    for block in blocks:
        for value, in struct.iter_unpack("<h", block):
            if first is None:
                first = value
            changed |= value != first
            clipped = clipped + 1 if value in (-32768, 32767) else 0
            if clipped >= 8:
                return "振幅が8サンプル以上連続で上限または下限に達しています"
    if not changed:
        return "無音または一定値です"
    return None


def _compress(sample):
    # Mirror compress_sample() in link.h, including saturation and inverted sign.
    value = min(32767, abs(sample) + 132)
    exponent = value.bit_length() - 8
    magnitude = (exponent << 4) | ((value >> (exponent + 3)) & 15)
    return 255 ^ (magnitude | (128 if sample < 0 else 0))


def _expand(code):
    # G.711 µ-law, segment exponent + 4-bit mantissa, signed 16-bit scale.
    n = code ^ 0xff
    value = ((132 + ((n & 15) << 3)) << ((n >> 4) & 7)) - 132
    return -value if n & 128 else value


def _tone_hz(samples, rate):
    import numpy as np

    if not np.isfinite(samples).all():
        raise ValueError("信号に不正な値があります")
    rms = math.sqrt(float(np.mean(samples ** 2)))
    if not .05 < rms < .95:
        raise ValueError("基準音の音量が範囲外です")
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    hz = float(spectrum.argmax()) * rate / len(samples)
    if abs(hz - 440) > 3:
        raise ValueError(f"440 Hzの基準音が {hz:.1f} Hz になりました")
    return hz


def playback():
    import numpy as np
    from scipy.io import wavfile
    from board import convert_voice

    wav = io.BytesIO()
    signal = np.sin(2 * np.pi * 440 * np.arange(12000) / 24000)
    wavfile.write(wav, 24000, (signal * 12000).astype(np.int16))
    data = convert_voice(wav.getvalue())
    # 500 ms at 7812.5 Hz plus two 128-sample ramps, padded to 1024-byte blocks.
    if len(data) != 5 * 1024:
        raise ValueError("転送ブロック数が5と異なります")
    samples = np.frombuffer(data, np.uint8, count=3907, offset=128)
    return _tone_hz((samples.astype(float) - 128) / 128, 7812.5)


def capture():
    from hearing import _prepare

    silence = b"\xff" * 2000
    tone = bytes(_compress(round(6000 * math.sin(2 * math.pi * 440 * n / 8000)))
                 for n in range(4000))
    samples = _prepare(silence + tone + silence)
    if samples is None or len(samples) != 16000:
        raise ValueError("認識前の信号が1秒分の16000サンプルになりません")
    return _tone_hz(samples[4000:12000], 16000)


def audio():
    results = []
    ok = True
    for label, check in (("USB再生変換", playback), ("マイク入力変換", capture)):
        try:
            results.append(f"{label} {check():.1f} Hz。")
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError) as exc:
            ok = False
            results.append(f"{label}を確認してください。{exc}")
    return ok, "".join(results)
