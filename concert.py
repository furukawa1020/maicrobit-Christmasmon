"""Render a short performance in the board's 24 kHz voice format."""
from dataclasses import dataclass
from io import BytesIO
import re
import wave

from play_requests import request_key
from spoken_input import spoken_numbers


def bell_tempo(text):
    match = re.fullmatch(r"ベルを?(?:テンポ|bpm)([0-9]{1,5})で(?:演奏して|鳴らして|弾いて)(?:ね|ください)?",
                         spoken_numbers(request_key(text)).lower())
    if match:
        tempo = int(match[1])
        return tempo if 40 <= tempo <= 200 else 0


def bell_notes_request(text):
    match = re.fullmatch(r"ベルで([ドレミファソラシどれみふぁそらし・]+)を?"
                         r"(?:演奏して|弾いて|鳴らして)(?:ね|ください)?", request_key(text))
    if not match:
        return None
    syllables = match[1].translate(str.maketrans("どれみふぁそらし", "ドレミファソラシ")).replace("・", "")
    pitches = {"ド": 72, "レ": 74, "ミ": 76, "ファ": 77, "ソ": 79, "ラ": 81, "シ": 83}
    names = re.findall(r"ファ|[ドレミソラシ]", syllables)
    if len(names) != 4 or "".join(names) != syllables:
        return ()
    return tuple(pitches[n] for n in names)


def ensemble_request(text):
    return bool(re.fullmatch(r"(?:ベルと(?:光の)?ドラム|(?:光の)?ドラムとベル)(?:を|で)?"
                             r"(?:合奏して|一緒に鳴らして|一緒に演奏して)(?:ね|ください)?", request_key(text)))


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
    remember: bool = False
    bpm: int = 120
    bell_times: tuple[float, ...] = ()
    harmony: tuple[int, ...] = ()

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
        times = self.bell_times or self.hits or tuple(i * 60 / self.bpm for i in range(len(self.notes)))
        starts = [round(t * rate) for t in times]
        mix = np.zeros(starts[-1] + rate)
        t = np.arange(rate) / rate
        envelope = np.minimum(t / .005, 1) * np.exp(-6*t)
        for i, key in enumerate(self.notes):
            phase = 2 * np.pi * 440 * 2**((key-69)/12) * t
            bell = np.sin(phase) + .3*np.sin(2.01*phase) + .12*np.sin(3.92*phase)
            at = starts[i]
            mix[at:at+rate] += bell * envelope
        if self.canon:
            # Second player enters two beats after the original line.
            delay = round(rate * 120 / self.bpm)
            mix = np.pad(mix, (0, delay)) + .72*np.pad(mix, (delay, 0))
        return mix

    def render(self):
        import numpy as np
        rate = 24000
        if self.notes:
            mix = self._bells(rate)
            if self.harmony:
                mix += .72 * Performance(self.title, self.harmony, bpm=self.bpm,
                                         bell_times=self.bell_times or self.hits)._bells(rate)
            if self.hits:
                drums = self._drums(rate)
                if len(drums) > len(mix):
                    mix = np.pad(mix, (0, len(drums)-len(mix)))
                mix[:len(drums)] += .85 * drums
        else:
            mix = self._drums(rate)
        pcm = (mix * (27000 / max(1, abs(mix).max()))).astype("<i2")
        data = BytesIO()
        with wave.open(data, "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", ""))
            output.writeframes(pcm.tobytes())
        return data.getvalue()
