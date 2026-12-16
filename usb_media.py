"""Explicit USB playback actions. Board microphone samples are never saved."""

from contextlib import closing
import io
from math import gcd
import time
import wave

from board import Board, RAMP_SAMPLES, VOICE_BLOCKS, convert_voice


def prepare_wav(path):
    """Convert common PCM16 exports to the chat speaker format without removing rests."""
    import numpy as np
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    try:
        with wave.open(str(path), "rb") as source:
            rate, channels = source.getframerate(), source.getnchannels()
            count = source.getnframes()
            if (source.getsampwidth() != 2 or channels not in (1, 2)
                    or rate not in (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)):
                raise ValueError("8〜48kHzの標準的な16ビットPCMのモノラルまたはステレオWAVを指定してください。")
            capacity = (VOICE_BLOCKS * 1024 - 2 * RAMP_SAMPLES) * 384 // 125
            if count * 24000 > capacity * rate:
                raise ValueError("本体の再生上限を超えます。約12秒以内の区間を選んでください。")
            raw = source.readframes(count)
            if not count or len(raw) != count * channels * 2:
                raise ValueError("WAVの音声データが不足しています。")
    except (EOFError, wave.Error, RuntimeError) as exc:
        raise ValueError("PCM形式のWAVを読み取れません。") from exc
    mono = np.frombuffer(raw, "<i2").reshape(-1, channels).mean(axis=1)
    divisor = gcd(rate, 24000)
    converted = resample_poly(mono, 24000 // divisor, rate // divisor)
    if not np.any(np.abs(converted) >= 1):
        raise ValueError("モノラルにすると無音です。別のWAVを指定してください。")
    data = io.BytesIO()
    wavfile.write(data, 24000, np.clip(np.rint(converted), -32768, 32767).astype(np.int16))
    return convert_voice(data.getvalue())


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


def play_file(port, path):
    pcm = prepare_wav(path)
    if not pcm:
        raise ValueError("WAVが本体の再生上限を超えます。")
    with closing(Board(port)) as board:
        previous = ready(board)
        board.send_voice(pcm)
        wait_for(board, lambda f: f.done != previous.done and not f.playing,
                 len(pcm) / 7812.5 + 2, "音声転送後に再生完了を確認できませんでした。")
    return True, "本体のスピーカーでWAVを再生しました。"
