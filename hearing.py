"""micro:bit の一発話をメモリ内で日本語に変換する。モデルはローカル限定。"""
from math import isfinite
from pathlib import Path
from pickle import UnpicklingError
import re

import numpy as np
from scipy.signal import butter, resample_poly, sosfiltfilt

from spoken_input import tidy_call


def _expand(code):
    # G.711 µ-law, segment exponent + 4-bit mantissa, signed 16-bit scale.
    n = code ^ 0xff
    value = ((132 + ((n & 15) << 3)) << ((n >> 4) & 7)) - 132
    return -value if n & 128 else value


_ULAW = np.array([_expand(i) for i in range(256)], dtype=np.float32)


class SpeechDetector:
    """Stream micro:bit µ-law frames into the local 8 kHz Silero model."""

    def __init__(self):
        import torch
        # Importing Silero changes PyTorch's global thread count. Our
        # detector uses ONNX, so leave Whisper's worker pool intact.
        threads = torch.get_num_threads()
        try:
            from silero_vad import load_silero_vad
            self.model = load_silero_vad(onnx=True)
        finally:
            torch.set_num_threads(threads)
        self.tensor = torch.from_numpy
        self.buffer = bytearray()
        self.score = 0.0
        self.dirty = False

    def reset(self):
        if self.dirty:
            self.model.reset_states()
            self.buffer.clear()
            self.score = 0.0
            self.dirty = False

    def feed(self, audio):
        # USB frames are 160 samples (20 ms), Silero steps are 256 (32 ms).
        self.dirty = True
        self.buffer.extend(audio)
        while len(self.buffer) >= 256:
            x = _ULAW[np.frombuffer(self.buffer, dtype=np.uint8, count=256)]
            del self.buffer[:256]
            # The board's microphone is quiet. Apply fixed gain to the detector
            # only, keeping the original speech for transcription.
            # A large DC bias can pin the amplified detector input at one
            # rail. Do not re-centre ordinary speech or modify USB samples.
            if x.min() > 4096 or x.max() < -4096:
                x -= x.mean()
            pcm = np.clip(x / 8192.0, -1.0, 1.0)
            score = self.model(self.tensor(pcm), 8000).item()
            if not 0 <= score <= 1:
                # Let the conversation fall back to level detection. Even a
                # single NaN could otherwise disable both start and end gates.
                raise ValueError("声の検出器の出力が正常な範囲を外れました。")
            self.score = score
        return self.score


def _voiced_periods(frames):
    # 40 ms windows, 20 ms apart. Use normalized autocorrelation to test
    # periods of roughly 80–440 Hz, independent of the voice's amplitude.
    windows = np.lib.stride_tricks.sliding_window_view(frames.ravel(), 320)[::160]
    windows = windows - windows.mean(axis=1, keepdims=True)
    lags = np.arange(18, 101)
    power = np.abs(np.fft.rfft(windows, n=640, axis=1)) ** 2
    dots = np.fft.irfft(power, n=640, axis=1)[:, lags]
    sums = np.cumsum(windows * windows, axis=1, dtype=np.float64)
    left = sums[:, 319 - lags]
    right = sums[:, -1:] - sums[:, lags - 1]
    scores = dots / np.sqrt(np.maximum(left * right, 1))
    # Favour the first strong peak over its multiples. A steady fan or
    # tone can be periodic too, so require variation across voiced frames.
    best = (scores - lags * .002).argmax(axis=1)
    voiced = scores[np.arange(len(best)), best] >= .72
    return lags[best[voiced]]


def _voiced_motion(frames, rms):
    """Look for a changing vocal period when a recording has no quiet margin."""
    if np.median(rms) < 40:
        return False
    periods = _voiced_periods(frames)
    if len(periods) < max(6, (len(frames) - 1) // 2):
        return False
    low, high = np.percentile(periods, [20, 80])
    return high >= low * 1.10


def _short_calls(frames, rms, floor):
    # Four or five consecutive 20 ms frames can be a short vowel. Check
    # three overlapping pitch estimates, not just a transient energy peak.
    loud = rms >= max(70, 2.2 * floor)
    edges = np.flatnonzero(np.diff(np.r_[False, loud, False]))
    starts = []
    for start, end in edges.reshape(-1, 2):
        if 4 <= end - start <= 5:
            periods = _voiced_periods(frames[start:end])
            if len(periods) >= 3 and periods.max() <= 1.2 * periods.min():
                starts.append(start)
    return starts


def _remove_hum(x):
    # At 8 kHz both 50 and 60 Hz occupy whole cycles in each 100 ms
    # block. Estimate the common component, never filter an entire band.
    count = len(x) // 800
    if count < 3:
        return
    blocks = x[:count * 800].reshape(count, 800)
    power = np.median(np.var(blocks, axis=1))
    if power < 40 ** 2:
        return
    bins = np.fft.rfft(blocks, axis=1)[:, :13] / 800

    def stable(index, minimum):
        column = bins[:, index]
        tone = np.median(column.real) + 1j * np.median(column.imag)
        # Require substantial energy and a common phase across the capture.
        if (2 * abs(tone) ** 2 < power * minimum or
                np.count_nonzero(abs(column - tone) <= .15 * abs(tone)) * 3 < 2 * count):
            return None
        return 2 * (tone * np.exp(2j * np.pi * index * np.arange(800) / 800)).real

    # A 50/60 Hz pair can dominate together while neither accounts for
    # 45% of total power. Require coherent phase and power in *both* bins.
    pair = {i: stable(i, .12) for i in (5, 6)}
    joint = (all(cycle is not None for cycle in pair.values())
             and sum(np.mean(cycle**2) for cycle in pair.values()) >= .72 * power)
    for index in (5, 6):
        fundamental = pair[index] if joint else stable(index, .45)
        if fundamental is not None:
            # 100/120 Hz may itself be a voice. Only remove this component
            # alongside its dominant, phase-stable mains fundamental.
            harmonic = stable(2 * index, .025)
            cycle = fundamental if harmonic is None else fundamental + harmonic
            blocks -= cycle
            x[count * 800:] -= cycle[:len(x) % 800]


def _reduce_rumble(x):
    """Only filter when most AC energy is below 35 Hz, well below vocal pitch."""
    # Exclude DC, otherwise a steady microphone offset can trip this gate.
    bins = np.abs(np.fft.rfft(x)[1:]) ** 2
    end = len(x) * 35 // 8000
    if bins[:end].sum() > .7 * bins.sum():
        # Keep timing intact for the short-call detector. Extend by 40 ms
        # at each edge to avoid manufacturing a voice onset at a cut.
        sos = butter(4, 60, btype="highpass", fs=8000, output="sos")
        x[:] = sosfiltfilt(sos, x, padlen=320)


def _stationary_whistle(x, index):
    # For off-bin tones refine frequency from the phase drift between halves.
    phase = -2j * np.pi * np.arange(len(x)) / len(x)
    projected = x * np.exp(phase * index)
    n = len(x) // 2
    drift = np.angle(projected[-n:].sum() * projected[:n].sum().conjugate())
    frequency = index + drift * len(x) / (2 * np.pi * (len(x)-n))
    basis = np.exp(phase * frequency)
    blocks = (basis * x)[:8*(len(x)//8)].reshape(8, -1).mean(axis=1)
    tone = blocks.mean()
    if abs(tone) >= 40 and np.all(np.abs(blocks - tone) <= .15 * abs(tone)):
        return 2 * (tone * basis.conjugate()).real


def _reduce_whistle(x):
    """Subtract a persistent high tone or two distinct stationary peaks."""
    if len(x) < 4800:
        return
    power = np.abs(np.fft.rfft(x)) ** 2
    power[0] = 0
    total = power.sum()
    first = power.argmax()
    if not 1600 <= first * 8000 / len(x) <= 3600 or power[first] < .12 * total:
        return
    tone = _stationary_whistle(x, first)
    if tone is None:
        return
    # Exclude sidelobes and close, beating frequencies. Limit the fit to
    # two peaks; a broader spectrum could be a consonant or music.
    gap = round(80 * len(x) / 8000)
    power[first-gap:first+gap+1] = 0
    second = power.argmax()
    variance = np.var(x)
    if 1600 <= second * 8000 / len(x) <= 3600 and power[second] >= .05 * total:
        other = _stationary_whistle(x, second)
        if (other is not None and np.var(other) >= .1 * variance
                and np.var(tone + other) >= .8 * variance):
            x -= tone + other
            return
    if np.var(tone) >= .7 * variance:
        x -= tone


def _prepare(audio):
    # One 8 kHz mono utterance, capped at 10 seconds. The caller handles VAD.
    if len(audio) < 1280:
        return None
    x = _ULAW[np.frombuffer(audio[:80000], dtype=np.uint8)]
    frames = x[:len(x) // 160 * 160].reshape(-1, 160)
    # Device restarts can leave different constant plateaus in one capture.
    # Centre each frame only when the silent frames disagree about the bias.
    # A single median would otherwise count an entire plateau as speech.
    flat = frames[np.ptp(frames, axis=1) == 0, 0]
    if len(flat) >= 4 and np.ptp(flat) >= 40:
        frames -= frames.mean(axis=1, keepdims=True)
        tail = x[len(frames)*160:]
        if len(tail):
            tail -= tail.mean()
    # A bump may pull the global mean far away from the mic's DC offset.
    _remove_hum(x)
    _reduce_rumble(x)
    _reduce_whistle(x)
    x -= np.median(frames.mean(axis=1))
    # A switch click can dominate a complete 20 ms frame while affecting
    # fewer than 0.6 ms of samples. Cap only those extreme impulses using
    # the fifth largest magnitude as the local reference.
    magnitude = np.abs(frames)
    local = np.partition(magnitude, -5, axis=1)[:, -5:]
    limit = local[:, :1]
    impulse = local.max(axis=1, keepdims=True) > np.maximum(350, limit * 8)
    np.copyto(frames, np.clip(frames, -limit, limit), where=impulse)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    # A 300 ms call occupies less than 5% of an 8 s manual capture.
    # Look for 6 active frames in any 200 ms instead of a global peak.
    floor = np.percentile(rms, 15)
    active = rms >= max(40, 1.35 * floor)
    # For a capture shorter than one window the energy baseline is not
    # reliable. Require changing pitch through _voiced_motion instead.
    windows = np.empty(0, dtype=int)
    if len(frames) >= 10:
        counts = np.convolve(active, np.ones(10, dtype=np.int32), mode="valid")
        windows = np.flatnonzero(counts >= 6)
        # A short call can precede or follow a longer phrase after a pause.
        # Include both in chronological order, leaving the pause intact.
        windows = np.union1d(windows, np.asarray(_short_calls(frames, rms, floor), dtype=int))
    if windows.size:
        # Keep half a second of context on either side, including soft syllables.
        start, end = max(0, windows[0] - 25), windows[-1] + 10 + 25
    elif _voiced_motion(frames, rms):
        start, end = 0, len(frames)
    else:
        return None
    # File inputs can end mid-frame. Keep this tail if the retained
    # interval reaches the last complete frame, even on longer captures.
    stop = None if end >= len(frames) else end * 160
    x = x[start * 160:stop]
    # A short tap can straddle two frames. Exclude only extreme outliers
    # from the gain estimate, preserving all samples and their timing.
    levels = rms[start:end]
    third_loudest = np.partition(levels, -3)[-3]
    reference = frames[start:end][levels <= 4 * third_loudest]
    scale = max(128.0, float(np.percentile(np.abs(reference), 99.9)))
    x = np.clip(x * (0.86 / scale), -1.0, 1.0)
    return resample_poly(x, 2, 1).astype(np.float32, copy=False)


def _repeated_frame(audio):
    # Check whole 20 ms packets only. A periodic tone can repeat too, so
    # use this as a diagnostic after failure, never as an input gate.
    n = min(len(audio), 80000) // 160
    if n < 25:
        return False
    frames = np.frombuffer(audio, dtype=np.uint8, count=n*160).reshape(n, 160)
    return np.std(_ULAW[frames[0]]) >= 40 and np.all(frames == frames[0])


def _at_recording_limit(audio):
    if len(audio) < 80000:
        return False
    # Require AC activity throughout the last 100 ms of the ten-second input.
    tail = _ULAW[np.frombuffer(audio, dtype=np.uint8, count=800, offset=79200)]
    return np.all(np.std(tail.reshape(5, 160), axis=1) >= 40)


def _sustained_clipping(audio):
    # Inspect the original signal, before automatic gain. A tap can span
    # two frames. Look for at least 5% full-scale samples in each of five
    # consecutive 20 ms frames, with both polarities to exclude flat data.
    length = min(len(audio), 80000) // 160 * 160
    if length < 5 * 160:
        return False
    pcm = _ULAW[np.frombuffer(audio, dtype=np.uint8, count=length)].reshape(-1, 160)
    peaks = np.count_nonzero(np.abs(pcm) == _ULAW[128], axis=1)
    clipped = (peaks >= 8) & (pcm.min(axis=1) < 0) & (pcm.max(axis=1) > 0)
    return np.any(np.convolve(clipped, np.ones(5, dtype=np.int32), mode="valid") == 5)


# Whisper sometimes transcribes background sounds as closed captions.
# Restrict removal to named sounds so parentheses in real requests survive.
_SOUND = r"(?:音楽|拍手|笑い声|歓声|雑音|無音|BGM|music|applause|laughter|cheering|noise|silence)"
# Labels like "効果音" can also be a request. Only strip them in brackets.
_LABEL = rf"(?:{_SOUND}|効果音|環境音|周囲の雑音|会場のざわめき|sound effects?|background noise)"
_SOUND_CAPTION = re.compile(
    rf"[（(［【\[]\s*{_LABEL}(?:\s*(?:と|[、,，・/&／＆]|and)\s*{_LABEL})*\s*[）)］】\]]", re.I)


# A short request is sometimes followed by a stock video outro. Require
# a complete preceding sentence before retaining any of the transcript.
_SIGN_OFF = (r"(?:ご?(?:視聴|清聴)ありがとう(?:ございました|ございます)?|"
             r"チャンネル登録(?:を)?(?:よろしく)?お願いします)")
_OUTRO = re.compile(
    rf"(?<=[。！？!?])\s*{_SIGN_OFF}(?:[\s。！？!?、,，]+{_SIGN_OFF})*[。！？!?\s]*\Z"
)


def _valid_scores(result):
    # NaN makes both < and > comparisons false. It must never authorize
    # a transcript that can turn the mic or chatter on or off.
    try:
        return (all(isfinite(value) for value in
                    (result.no_speech_prob, result.avg_logprob, result.compression_ratio))
                and 0 <= result.no_speech_prob <= 1 and result.compression_ratio >= 0)
    except (AttributeError, TypeError):
        return False


def _clean(result, *, min_logprob=-1.12):
    if (not _valid_scores(result) or result.no_speech_prob > 0.72 or result.avg_logprob < min_logprob
            or result.compression_ratio > 2.0):
        return ""
    raw = getattr(result, "text", None)
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = _SOUND_CAPTION.sub("", raw).strip()
    while tail := _OUTRO.search(text):
        text = text[:tail.start()]
    text = tidy_call(text)
    key = re.sub(r"[\s。、!?！？.,♪〜～…・]+", "", text)
    if not re.search(r"[ぁ-んァ-ヶ一-龥A-Za-z0-9]", key):
        return ""
    if re.search(r"(?:ご?(?:視聴|清聴)ありがとう|チャンネル登録|字幕提供)", key):
        return ""
    if re.fullmatch(rf"(?:{_SOUND}+|[あえうん]ー*)", key, re.I):
        return ""
    if re.search(r"(.{2,12})\1{3,}", key):
        return ""
    # The onboard greeting names a fairy. Keep this homophone correction
    # scoped to the complete introduction, including the Christmas greeting.
    if re.fullmatch(r"メリークリスマス(?:僕|ぼく)は陽性サンタ(?:もん|モン)なのだ", key):
        text = text.replace("陽性", "妖精")
    # Correct clipped calls only before a direct request, not e.g. サンタも来る.
    text = re.sub(r"^(?:(?:ねえ|ねぇ|え)[、,?？\s]*)?(?:サンタ|さんた)[もモ][、,\s]*"
                  r"(?=自己紹介|何回|お名前|歌って|ジングルベル)",
                  "サンタもん、", text)
    # For instruments, require a separate vocative and an entire command.
    call = re.match(r"^(?:(?:ねえ|ねぇ)[、,\s]*)?(?:サンタ|さんた)[もモ][、,\s]+", text)
    if call:
        from concert import bell_notes_request, bell_replay, bell_tempo, drum_replay, ensemble_request
        request = text[call.end():]
        if (bell_replay(request) is not None or bell_tempo(request) or bell_notes_request(request)
                or drum_replay(request) or ensemble_request(request)):
            text = "サンタもん、" + request
    # The 8 kHz link can drop the final ん and confuse 住む with 積む.
    # Restrict the correction to an addressed question about Santa's home.
    if re.fullmatch(r"(?:ねえ|ねぇ|ねー)?(?:サンタ|さんた)[もモ][んン]?(?:どこ|何処)に?[積住す]んで(?:い?る|いますか)(?:の)?", key):
        text = re.sub(r"(?:サンタ|さんた)[もモ][んン]?", "サンタもん", text, count=1)
        text = text.replace("積んで", "住んで")
    # Correct the product names only when both parts are present. Whisper
    # often hears ずんだ as すんだ on the 8 kHz link.
    return re.sub(r"(?:すんだ|スンダ|住んだ|ズンダ|ずんだ)(サンタ|さんた|モン|もん|もち|餅)",
                  lambda m: "ずんだ" + {"さんた": "サンタ", "モン": "もん"}.get(m[1], m[1]), text)


# Local checkpoints can fail while opening, decoding the archive or applying
# its weights. A broken candidate must not disable a second working file.
_CHECKPOINT_ERRORS = (OSError, RuntimeError, EOFError, UnpicklingError, KeyError, ValueError, TypeError)


class Hearing:
    """8 kHz µ-law bytes -> Japanese text. An empty string means no reliable words."""

    last_hint = ""

    def __init__(self):
        import torch
        import whisper

        root = Path.home() / ".cache" / "whisper"
        base, small = root / "base.pt", root / "small.pt"
        gpu = torch.cuda.is_available()
        candidates = (small, base) if gpu else (base, small)
        files = [path for path in candidates if path.is_file()]
        if not files:
            raise FileNotFoundError(f"Whisperの base.pt または small.pt を {root} に用意してください。")
        # Keep CPU capacity available for Ollama and VOICEVOX during setup.
        torch.set_num_threads(min(4, torch.get_num_threads()))
        # Passing a file path keeps Whisper from trying to download weights.
        self._base = base
        for path in files:
            try:
                self._model = whisper.load_model(str(path), device="cpu").eval()
                break
            except _CHECKPOINT_ERRORS:
                continue
        else:
            names = "、".join(path.name for path in files)
            raise RuntimeError(f"Whisperの {names} を読み込めません。モデルファイルを確認してください。")
        self.model_name = path.stem
        self.device = "cpu"
        if gpu:
            try:
                self._model.to("cuda")
                self.device = "cuda"
            except RuntimeError:
                self._use_cpu()

    def _use_cpu(self):
        import whisper
        self._model.cpu()
        if self.model_name == "small" and self._base.is_file():
            try:
                self._model = whisper.load_model(str(self._base), device="cpu").eval()
            except _CHECKPOINT_ERRORS:
                # The current small model is usable on CPU even without base.
                pass
            else:
                self.model_name = "base"
        self.device = "cpu"

    def _decode(self, pcm):
        import torch
        import whisper

        with torch.inference_mode():
            mel = whisper.log_mel_spectrogram(
                whisper.pad_or_trim(pcm), n_mels=self._model.dims.n_mels
            ).to(self.device)
            options = dict(language="ja", task="transcribe", fp16=self.device == "cuda",
                           without_timestamps=True, temperature=0, sample_len=96,
                           beam_size=3 if self.device == "cuda" else None)
            result = whisper.decode(self._model, mel, whisper.DecodingOptions(**options))
            if not _valid_scores(result):
                if self.device == "cuda":
                    # Use the existing one-time CPU retry for this utterance.
                    raise RuntimeError("音声認識の信頼度を計算できませんでした。")
                return ""
            # On CPU, spend a second search only on a plausible short phrase
            # just below the greedy cutoff. Never accept the weaker threshold.
            if (self.device == "cpu" and len(pcm) <= 3 * 16000
                    and result.no_speech_prob <= .35 and result.avg_logprob < -1.12
                    and _clean(result, min_logprob=-1.28)):
                options["beam_size"] = 3
                result = whisper.decode(self._model, mel, whisper.DecodingOptions(**options))
            return _clean(result)

    def transcribe(self, audio: bytes) -> str:
        self.last_hint = ""
        pcm = _prepare(audio)
        if pcm is not None:
            try:
                text = self._decode(pcm)
            except RuntimeError:
                # A local language model may temporarily exhaust the GPU memory.
                if self.device == "cpu":
                    raise
                self._use_cpu()
                text = self._decode(pcm)
            if text:
                return text
        if _sustained_clipping(audio):
            self.last_hint = "音が大きく、音割れの可能性があります。本体のマイクから少し離れて話してね。"
        elif pcm is None and len(audio) >= 4000 and not np.ptp(
                _ULAW[np.frombuffer(audio[:80000], dtype=np.uint8)]):
            self.last_hint = ("声の区間が見つかりません。入力が一定です。"
                              "本体のマイクがオンか、USB接続に問題がないか確認してね。")
        elif _repeated_frame(audio):
            self.last_hint = "同じ波形が繰り返されています。一定の音が近くにないか、USB接続とマイクを確認してね。"
        elif pcm is None:
            self.last_hint = "声の区間が見つかりません。本体のマイクから10〜20cmで話してね。"
        elif _at_recording_limit(audio):
            self.last_hint = ("録音上限の10秒まで音が続きました。最後が切れたかもしれません。"
                              "質問を短く区切って話してね。")
        else:
            self.last_hint = "音は届きましたが、言葉を聞き取れませんでした。短い言葉でもう一度どうぞ。"
        return ""
