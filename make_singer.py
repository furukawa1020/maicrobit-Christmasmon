"""Build the micro:bit 'ら' instrument from VOICEVOX:ずんだもん singing.

Run only to regenerate singer_bank.h. There is no engine or file access on
the board. Each source has a short sampled consonant and a sequence of
phase-aligned, band-limited cycles of its vowel.
"""
import io
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from scipy import signal
from scipy.io import wavfile

from make_carols import RATE, post, score_pitches
from make_voice import engine

KEYS = range(59, 77, 2)
HERTZ = 440 * 2 ** ((np.array(KEYS) - 69) / 12)
PAUSE, LENGTH = 22, 60  # VOICEVOX frames of 256 samples at 24 kHz
ATTACK, FRAMES, CYCLE = 384, 19, 64
BOARD_RATE = 7812.5


def render(url):
    rest = {"lyric": "", "frame_length": PAUSE}
    notes = [rest]
    for key in KEYS:
        notes.extend([{"lyric": "ら", "key": key, "frame_length": LENGTH}, rest])
    query = json.loads(post(url, "sing_frame_audio_query", 6000, {"notes": notes}))
    pitch = score_pitches(query, notes, "鼻歌用の音源")
    query.update(outputSamplingRate=RATE, outputStereo=False)
    # Keep the natural articulation of the r. Hold a steady vowel so the
    # board can add its own pitch contour without doubling the vibrato.
    for i, hz in enumerate(HERTZ):
        start = PAUSE + i * (LENGTH + PAUSE)
        for frame in range(start - 4, start + LENGTH - 8):
            blend = min(1, (frame - start + 5) / 4)
            pitch[frame] += blend * (hz - pitch[frame])
    raw = post(url, "frame_synthesis", 3003, query)  # VOICEVOX:ずんだもん
    rate, samples = wavfile.read(io.BytesIO(raw))
    if (rate != RATE or samples.dtype != np.int16 or samples.shape != (len(pitch) * 256,)):
        raise ValueError("鼻歌用の音源の形式または長さが楽譜と一致しません。")
    return samples.astype(float)


def align_vowels(frames):
    """Phase-align audible cycles before interpolating weak or missing ones."""
    level = np.sqrt(np.mean(frames**2, axis=1))
    valid = np.flatnonzero(np.isfinite(level) & (level >= 1))
    if not len(valid):
        raise ValueError("母音の波形を取得できません。")
    shifts = (np.arange(CYCLE)[None, :] + np.arange(CYCLE)[:, None]) % CYCLE
    for previous, index in zip(valid, valid[1:]):
        candidates = frames[index][shifts]
        frames[index] = candidates[np.argmax(candidates @ frames[previous])]
    if len(valid) != len(frames):
        # Interpolate each point along the time axis. At the ends use
        # the nearest valid cycle, rather than fading to or from zero.
        positions = np.arange(len(frames))
        for column in range(CYCLE):
            frames[:, column] = np.interp(positions, valid, frames[valid, column])
    return frames


def instrument(samples, start, hz):
    # Take the r and first few milliseconds of the vowel as real PCM.
    first = start - 4 * 256
    attack = signal.resample_poly(samples[first:first + 1800], 125, 384)[:ATTACK]
    attack -= attack.mean()
    # Measure the harmonics ~25 ms apart. Leave headroom below Nyquist
    # for pitching a sample up by one semitone and adding vibrato.
    harmonics = np.arange(1, int(3550 / hz) + 1)
    t = np.arange(-240, 240)
    window = np.hanning(len(t))
    projection = np.exp(-2j * np.pi * np.outer(harmonics * hz / RATE, t))
    # Match phase at the start of the 64-sample consonant/vowel overlap.
    offset = ((ATTACK - 64) / BOARD_RATE - (start - first) / RATE) * hz
    oscillators = np.exp(2j * np.pi * np.outer(harmonics, np.arange(CYCLE) / CYCLE + offset))
    frames = []
    for i in range(FRAMES):
        center = start + round(i * 192 * RATE / BOARD_RATE)
        amplitudes = projection @ (samples[center + t] * window) * (2 / window.sum())
        cycle = np.real(amplitudes @ oscillators)
        frames.append(cycle)
    frames = align_vowels(np.array(frames))
    level = np.sqrt(np.mean(frames**2, axis=1))
    if not np.isfinite(attack).all() or not np.all(level > 0):
        raise ValueError("鼻歌の音源に補間できない区間があります。")
    # Moderate compression keeps the tap audible on the small speaker.
    reference = np.median(level)
    attack *= 34 / max(reference, np.sqrt(np.mean(attack**2)))
    frames *= (36 / np.sqrt(reference * level))[:, None]
    data = np.concatenate((attack, frames.ravel()))
    return np.rint(119 * np.tanh(data / 119)).astype(np.int8)


def write_bank(samples):
    instruments = []
    for i, hz in enumerate(HERTZ):
        start = (PAUSE + i * (LENGTH + PAUSE)) * 256
        try:
            instruments.append(instrument(samples, start, hz))
        except ValueError as exc:
            raise ValueError(f"鼻歌用の音源 {i+1}（MIDI {KEYS[i]}）を確認してください。{exc}") from exc
    path = Path(__file__).with_name("singer_bank.h")
    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False) as f:
            staged = Path(f.name)
            _write_header(f, instruments)
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def _write_header(f, instruments):
    print("// Generated by make_singer.py. Voice: VOICEVOX:ずんだもん", file=f)
    print("static const uint16_t singer_splits[] = {", file=f)
    print("    " + ", ".join(str(round(v)) for v in np.sqrt(HERTZ[:-1] * HERTZ[1:])), file=f)
    print("};", file=f)
    print(f"static const int8_t singer_bank[{len(KEYS)}][{ATTACK + FRAMES * CYCLE}] = {{", file=f)
    for hz, data in zip(HERTZ, instruments):
        print(f"    {{ // {hz:.1f} Hz", file=f)
        for j in range(0, len(data), 32):
            print("        " + ",".join(map(str, data[j:j + 32])) + ",", file=f)
        print("    },", file=f)
    print("};", file=f)


if __name__ == "__main__":
    with engine() as local:
        write_bank(render(local))
