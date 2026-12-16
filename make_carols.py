"""Render two short vocal scores through the installed VOICEVOX song engine.

The first melody and both sets of lyrics were written for サンタもん.
The second melody is an arrangement of J. Pierpont's Jingle Bells.
"""
import io
import json
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from urllib.request import Request

import numpy as np
from scipy.io import wavfile

from carols import SPARK, BELLS
from make_voice import LOCAL, OUTPUT, checked_voice, engine

RATE = 24000

# Tuples are (mora, MIDI key, duration in units). Dash represents a rest.
SPARK_NOTES = [
    ("す", 62, 1), ("ぱ", 66, 2), ("く", 64, 1), ("が", 62, 1), ("れ", 69, 2), ("じ", 66, 1),
    ("ほ", 67, 1), ("し", 69, 1), ("が", 71, 2), ("ふ", 69, 1), ("る", 66, 2), ("-", 0, 1),
    ("ぼ", 64, 1), ("く", 66, 1), ("わ", 67, 2), ("さ", 71, 1), ("ん", 71, 1),
    ("た", 69, 2), ("も", 66, 2), ("ん", 66, 1), ("-", 0, 1),
    ("め", 69, 1), ("り", 73, 2), ("く", 71, 1), ("り", 69, 1), ("す", 67, 1),
    ("ま", 64, 2), ("す", 62, 3), ("-", 0, 1),
]
RING = [("じ", 66, 1), ("ん", 66, 1), ("ぐ", 66, 1), ("る", 66, 1),
        ("べ", 66, 2), ("る", 66, 2)]
BELLS_NOTES = RING * 2 + [
    ("ほ", 66, 2), ("し", 69, 2), ("の", 62, 3), ("そ", 64, 1), ("ら", 66, 6), ("-", 0, 2),
    ("そ", 67, 2), ("り", 67, 2), ("に", 67, 2), ("の", 67, 2),
    ("り", 67, 2), ("こ", 66, 2), ("み", 66, 2), ("ぼ", 66, 1), ("く", 66, 1),
    ("も", 66, 2), ("と", 64, 2), ("ぶ", 64, 2), ("の", 69, 2), ("だ", 62, 6), ("-", 0, 2),
]

D, G, A, EM, BM = (50, 54, 57), (55, 59, 62), (57, 61, 64), (52, 55, 59), (47, 50, 54)
PIECES = (
    (SPARK, 20, SPARK_NOTES, 4, [D, D, G, D, EM, G, BM, A, A, D]),
    (BELLS, 12, BELLS_NOTES, 8, [D, D, D, D, G, D, A, D]),
)


def post(url, endpoint, speaker, data):
    req = Request(f"{url}/{endpoint}?speaker={speaker}", data=json.dumps(data).encode(),
                  headers={"Content-Type": "application/json"})
    with LOCAL.open(req, timeout=90) as res:
        return res.read()


def score_pitches(query, score, title):
    """Require one usable frequency per score frame before editing or decoding."""
    pitch = query.get("f0") if isinstance(query, dict) else None
    if not isinstance(pitch, list) or len(pitch) != sum(row["frame_length"] for row in score):
        raise ValueError(f"{title} の音程データと楽譜の長さが一致しません。")
    if any(type(f) not in (int, float) or not 0 <= f < RATE / 2 for f in pitch):
        raise ValueError(f"{title} の音程データに不正な値があります。")
    return pitch


def bell(track, at, note, strength, decay):
    pos = round(at * RATE)
    t = np.arange(min(len(track) - pos, int(RATE * 1.6))) / RATE
    phase = 2 * np.pi * 440 * 2 ** ((note - 69) / 12) * t
    wave = np.sin(phase) + .28 * np.sin(phase * 2.01) + .11 * np.sin(phase * 3.13)
    track[pos:pos+len(t)] += strength * np.minimum(1, t * 320) * np.exp(-t * decay) * wave


def bell_gain(voice):
    """Duck the backing track by up to 6 dB while a syllable is audible."""
    hop = RATE // 100  # 10 ms
    padded = np.pad(voice, (0, -len(voice) % hop)).reshape(-1, hop)
    levels = np.sqrt(np.mean(padded**2, axis=1))
    # The vocal track has already been normalized to 0.22 RMS. Leave
    # the intro alone, then ease the bells out and back between phrases.
    targets = 1 - .5 * np.clip((levels - .02) / .10, 0, 1)
    attack = 1 - np.exp(-.01 / .012)
    release = 1 - np.exp(-.01 / .12)
    points = [1.0]
    for target in targets:
        current = points[-1]
        step = attack if target < current else release
        points.append(current + (target - current) * step)
    return np.interp(np.arange(len(voice)), np.arange(len(points)) * hop, points)


def render(url, frames_per_sec, part):
    song, unit, notes, bar, harmony = part
    rest = {"lyric": "", "frame_length": 36}
    score = [rest]
    for lyric, key, beats in notes:
        length = beats * unit
        if key:
            score.append({"lyric": lyric, "key": key, "frame_length": length})
        else:
            score.append({"lyric": "", "frame_length": length})
    score[-1]["frame_length"] += 35
    if sum(row[2] for row in notes) != bar * len(harmony):
        raise ValueError(f"{song.title} の歌と伴奏の長さが一致しません。")
    if not np.isfinite(frames_per_sec) or not 0 < frames_per_sec <= RATE:
        raise ValueError("歌唱エンジンのフレームレートが不正です。")
    # 6000 supplies note timing and pitches, 3003 decodes the Zundamon voice.
    query = json.loads(post(url, "sing_frame_audio_query", 6000, {"notes": score}))
    pitch = score_pitches(query, score, song.title)
    frames = len(pitch)
    sung = np.repeat([bool(note["lyric"]) for note in score],
                     [note["frame_length"] for note in score])
    # Allow unvoiced consonants, but require voiced audio over at least
    # a fifth of the written notes. Never count the intro or rests.
    voiced = np.flatnonzero(sung & (np.asarray(pitch) >= 50))
    required = max(1, (sung.sum() + 4) // 5)
    if len(voiced) < required:
        raise ValueError(f"{song.title} の歌唱区間に有声の音程が足りません。")
    query.update(outputSamplingRate=RATE, outputStereo=False)
    raw = post(url, "frame_synthesis", 3003, query)
    try:
        checked_voice(raw)
    except OSError as exc:
        raise ValueError(f"{song.title} の歌声を確認してください。{exc}") from exc
    _, vocal = wavfile.read(io.BytesIO(raw))
    if len(vocal) != round(frames * RATE / frames_per_sec):
        raise ValueError(f"{song.title} の歌声の長さが楽譜と一致しません。")
    # DC-free RMS per pitch frame, with a -60 dBFS floor. A single
    # click must not cause a nearly silent render to be amplified.
    edges = np.rint(np.arange(frames + 1) * RATE / frames_per_sec).astype(int)
    audible = sum(np.std(vocal[edges[i]:edges[i+1]]) >= 32 for i in voiced)
    if audible < required:
        raise ValueError(f"{song.title} の歌唱区間で歌声を十分に検出できません。")
    voice = vocal.astype(float) / 32768
    voice *= .22 / np.sqrt(np.mean(voice**2))
    mix = np.zeros_like(voice)
    bar_time = unit * bar / frames_per_sec
    start = 36 / frames_per_sec
    bell(mix, .025, 81, .13, 6)
    bell(mix, .18, 86, .11, 6)
    for i, chord in enumerate(harmony):
        at = start + i * bar_time
        for j, key in enumerate(chord):
            bell(mix, at + .018*j, key + 12, .045, 3.5)
        bell(mix, at + bar_time / 2, chord[2] + 24, .053, 7)
    bell(mix, start + (len(harmony)-.37)*bar_time, 86, .085, 5)
    combined = np.tanh(voice * 1.25 + mix * bell_gain(voice))
    combined[-2400:] *= np.linspace(1, 0, 2400)
    return np.rint(30200 * combined).astype(np.int16)


def render_all(url):
    OUTPUT.mkdir(exist_ok=True)
    with LOCAL.open(url + "/engine_manifest", timeout=5) as res:
        fps = json.load(res)["frame_rate"]
    # Never replace the first song while the second one is still being synthesized.
    songs = [(part[0], render(url, fps, part)) for part in PIECES]
    # Stage on the destination volume. If a later WAV is locked during
    # replacement, roll back any files already installed in this batch.
    with TemporaryDirectory(dir=OUTPUT) as folder:
        staged = []
        for song, samples in songs:
            target = OUTPUT / f"{song.stem}.wav"
            source = Path(folder) / target.name
            wavfile.write(source, RATE, samples)
            backup = Path(folder) / (target.name + ".bak") if target.exists() else None
            if backup:
                copy2(target, backup)
            staged.append((source, target, backup))
        replaced = []
        try:
            for source, target, backup in staged:
                source.replace(target)
                replaced.append((target, backup))
        except BaseException:
            for target, backup in reversed(replaced):
                if backup:
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise
    for song, samples in songs:
        print(f"{song.title}  {len(samples)/RATE:.2f} s")


if __name__ == "__main__":
    with engine() as local:
        render_all(local)
