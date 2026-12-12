"""micro:bit の一発話をメモリ内で日本語に変換する。モデルはローカル限定。"""
from pathlib import Path
import re

import numpy as np
from scipy.signal import resample_poly


def _expand(code):
    # G.711 µ-law, segment exponent + 4-bit mantissa, signed 16-bit scale.
    n = code ^ 0xff
    value = ((132 + ((n & 15) << 3)) << ((n >> 4) & 7)) - 132
    return -value if n & 128 else value


_ULAW = np.array([_expand(i) for i in range(256)], dtype=np.float32)


def _prepare(audio):
    # One 8 kHz mono utterance, capped at 10 seconds. The caller handles VAD.
    if len(audio) < 1600:
        return None
    x = _ULAW[np.frombuffer(audio[:80000], dtype=np.uint8)]
    x -= x.mean()
    frames = x[:len(x) // 160 * 160].reshape(-1, 160)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    floor, peak = np.percentile(rms, [15, 95])
    # Reject silence, steady background noise and isolated clicks.
    if peak < 40 or peak < 1.4 * floor or np.count_nonzero(rms > max(28, peak * 0.12)) < 6:
        return None
    scale = max(128.0, float(np.percentile(np.abs(x), 99.9)))
    x = np.clip(x * (0.86 / scale), -1.0, 1.0)
    return resample_poly(x, 2, 1).astype(np.float32, copy=False)


def _clean(result):
    if (result.no_speech_prob > 0.72 or result.avg_logprob < -1.12
            or result.compression_ratio > 2.0):
        return ""
    text = result.text.strip()
    key = re.sub(r"[\s。、!?！？.,♪〜～…・]+", "", text)
    if not re.search(r"[ぁ-んァ-ヶ一-龥A-Za-z0-9]", key):
        return ""
    if re.search(r"(?:ご?視聴ありがとう|チャンネル登録|字幕提供|ご清聴ありがとう)", key):
        return ""
    if re.fullmatch(r"(?:音楽|拍手|笑い声|無音|[あえうん]ー*)", key):
        return ""
    if re.search(r"(.{2,12})\1{3,}", key):
        return ""
    # Correct the product names only when both parts are present. Whisper
    # often hears ずんだ as すんだ on the 8 kHz link.
    return re.sub(r"(?:すんだ|スンダ|住んだ|ズンダ|ずんだ)(サンタ|さんた|モン|もん|もち|餅)",
                  lambda m: "ずんだ" + {"さんた": "サンタ", "モン": "もん"}.get(m[1], m[1]), text)


class Hearing:
    """8 kHz µ-law bytes -> Japanese text. An empty string means no reliable words."""

    def __init__(self):
        import torch
        import whisper

        path = Path.home() / ".cache" / "whisper" / "base.pt"
        if not path.is_file():
            raise FileNotFoundError(f"Whisperの日本語対応モデルが見つかりません。{path}")
        # Keep CPU capacity available for Ollama and VOICEVOX during setup.
        torch.set_num_threads(min(4, torch.get_num_threads()))
        # Passing a file path keeps Whisper from trying to download weights.
        self._model = whisper.load_model(str(path), device="cpu").eval()
        self.device = "cpu"
        if torch.cuda.is_available():
            try:
                self._model.to("cuda")
                self.device = "cuda"
            except RuntimeError:
                self._model.cpu()

    def _decode(self, pcm):
        import torch
        import whisper

        with torch.inference_mode():
            mel = whisper.log_mel_spectrogram(
                whisper.pad_or_trim(pcm), n_mels=self._model.dims.n_mels
            ).to(self.device)
            options = whisper.DecodingOptions(
                language="ja", task="transcribe", fp16=self.device == "cuda",
                without_timestamps=True, temperature=0, sample_len=96,
                beam_size=3 if self.device == "cuda" else None,
            )
            return _clean(whisper.decode(self._model, mel, options))

    def transcribe(self, audio: bytes) -> str:
        pcm = _prepare(audio)
        if pcm is None:
            return ""
        try:
            return self._decode(pcm)
        except RuntimeError:
            # A local language model may temporarily exhaust the GPU memory.
            if self.device == "cpu":
                raise
            self._model.cpu()
            self.device = "cpu"
        return self._decode(pcm)
