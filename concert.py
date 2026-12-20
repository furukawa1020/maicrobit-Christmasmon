"""Render a short performance in the board's 24 kHz voice format."""
from dataclasses import dataclass
from io import BytesIO
import re
import wave

from play_requests import request_key


def drum_replay(text):
    return bool(re.fullmatch(r"(?:さっきの|今の)?(?:光の)?ドラム(?:のリズム)?を?"
                             r"(?:もう(?:一|1)(?:度|回)(?:鳴らして|聴かせて)?|再生して)(?:ね|ください)?",
                             request_key(text)))


def bell_replay(text):
    match = re.fullmatch(r"(?:さっきの|作った)?ベル(?:の曲|の演奏)?を?"
                         r"(輪唱して|もう(?:一|1)度|もう(?:一|1)回|再生して)(?:鳴らして|聴かせて|ね)?",
                         request_key(text))
    if match:
        return match[1] == "輪唱して"


@dataclass(frozen=True)
class Performance:
    title: str
    notes: tuple[int, ...]
    canon: bool = False
    hits: tuple[float, ...] = ()

    def _drums(self, rate):
        import numpy as np
        mix = np.zeros(round(self.hits[-1]*rate) + rate//4)
        t = np.arange(rate//4) / rate
        # A falling pitch and a brief upper partial keep the attack audible
        # after the board's low-frequency cut.
        phase = 2*np.pi*(330*t + 6*(1-np.exp(-65*t)))
        hit = np.exp(-27*t) * (np.sin(phase) + .28*np.sin(2.3*phase))
        for offset in self.hits:
            at = round(offset*rate)
            mix[at:at+len(hit)] += hit
        return mix

    def _bells(self, rate):
        import numpy as np
        mix = np.zeros((len(self.notes) + 1) * rate // 2)
        t = np.arange(rate) / rate
        envelope = np.minimum(t / .005, 1) * np.exp(-6*t)
        for i, key in enumerate(self.notes):
            phase = 2 * np.pi * 440 * 2**((key-69)/12) * t
            bell = np.sin(phase) + .3*np.sin(2.01*phase) + .12*np.sin(3.92*phase)
            at = i * rate // 2
            mix[at:at+rate] += bell * envelope
        if self.canon:
            # Second player enters two beats after the original line.
            mix = np.pad(mix, (0, rate)) + .72*np.pad(mix, (rate, 0))
        return mix

    def render(self):
        import numpy as np
        rate = 24000
        mix = self._drums(rate) if self.hits else self._bells(rate)
        pcm = (mix * (27000 / max(1, abs(mix).max()))).astype("<i2")
        data = BytesIO()
        with wave.open(data, "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", ""))
            output.writeframes(pcm.tobytes())
        return data.getvalue()
