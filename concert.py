"""Render a short performance in the board's 24 kHz voice format."""
from dataclasses import dataclass
from io import BytesIO
import wave


@dataclass(frozen=True)
class Performance:
    title: str
    notes: tuple[int, ...]

    def render(self):
        import numpy as np
        rate = 24000
        mix = np.zeros((len(self.notes) + 1) * rate // 2)
        t = np.arange(rate) / rate
        envelope = np.minimum(t / .005, 1) * np.exp(-6*t)
        for i, key in enumerate(self.notes):
            phase = 2 * np.pi * 440 * 2**((key-69)/12) * t
            bell = np.sin(phase) + .3*np.sin(2.01*phase) + .12*np.sin(3.92*phase)
            at = i * rate // 2
            mix[at:at+rate] += bell * envelope
        pcm = (mix * (27000 / max(1, abs(mix).max()))).astype("<i2")
        data = BytesIO()
        with wave.open(data, "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", ""))
            output.writeframes(pcm.tobytes())
        return data.getvalue()
