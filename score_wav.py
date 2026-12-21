"""Synthesize a portable PCM recording from arranged notes, without microphone data."""

from io import BytesIO
import wave

from score import PPQ, tempo


RATE = 44100


def rehearsal_wav(notes, speed=100):
    """Left ear plays the lead. The right ear plays only canon and accompaniment."""
    return render_wav(notes, speed, split=True)


def backing_wav(notes, speed=100):
    """Mute the lead while keeping the timing and full duration of the song."""
    return render_wav(notes, speed, backing=True)


def guide_wav(notes, speed=100):
    return render_wav(notes, speed, backing=True, guide=True)


def counted_wav(notes, speed=100, *, beats=4):
    """Add a one-bar count-in without normalizing or resampling the song again."""
    return render_wav(notes, speed, count_in=beats)


def metronome_wav(notes, speed=100, *, beats=4):
    return render_wav(notes, speed, click=beats)


def count_in_samples(beats, speed):
    import numpy as np

    beat_samples = RATE * tempo(speed) / 1_000_000
    lead = np.zeros(round(beats * beat_samples), dtype="<i2")
    for beat in range(beats):
        start = round(beat * beat_samples)
        tone = click_sound(beat == 0)
        lead[start:start+len(tone)] = np.rint(tone)
    return lead


def click_sound(accent):
    import numpy as np

    t = np.arange(RATE // 20) / RATE
    hz, gain = (1320, 21000) if accent else (880, 14500)
    return gain * np.hanning(len(t)) * np.sin(2 * np.pi * hz * t)


def render_wav(notes, speed=100, *, split=False, backing=False, count_in=0, click=0, guide=False):
    import numpy as np

    samples_per_tick = RATE * tempo(speed) / (PPQ * 1_000_000)
    length = round(max((n.end for n in notes), default=0) * samples_per_tick)
    channels = 2 if split else 1
    mix = np.zeros((length, channels), dtype=np.float32)
    cue = min((n.start for n in notes if not n.channel), default=None) if guide else None
    for n in notes:
        if backing and n.channel == 0 and n.start != cue:
            continue
        start = round(n.start * samples_per_tick)
        end = round(n.end * samples_per_tick)
        count = end-start
        t = np.arange(count) / RATE
        hz = 440 * 2**((n.key-69) / 12)
        phase = 2 * np.pi * hz * t
        tone = np.sin(phase)
        # A bright attack followed by a softer sustain. Omit overtones above
        # Nyquist even for the highest transposed MIDI notes.
        for harmonic, gain in ((2, .28), (3, .10), (4, .04)):
            if harmonic * hz < RATE/2:
                tone += gain * np.sin(phase*harmonic) * np.exp(-harmonic*t)

        attack = min(round(.006*RATE), count//2)
        release = min(round(.025*RATE), count//2)
        envelope = .60 + .40*np.exp(-3*t)
        if attack:
            envelope[:attack] *= np.linspace(0, 1, attack)
        if release:
            envelope[-release:] *= np.linspace(1, 0, release)
        channel = 1 if split and n.channel else 0
        mix[start:end, channel] += tone * envelope * (1, .70, .38)[n.channel]

    if click:
        # Round each onset from tick zero to avoid cumulative drift.
        sounds = (click_sound(False), click_sound(True))
        for beat, tick in enumerate(range(0, max((n.end for n in notes), default=0), PPQ)):
            start = round(tick * samples_per_tick)
            sound = sounds[beat % click == 0][:length-start]
            mix[start:start+len(sound)] += sound[:, None] / 30000

    # Normalize only once after adding the voices, leaving headroom for playback.
    peak = np.max(np.abs(mix), initial=0)
    if peak:
        mix *= 30000 / peak
    pcm = np.rint(mix).astype("<i2")
    if count_in:
        lead = count_in_samples(count_in, speed)
        pcm = np.concatenate((np.repeat(lead[:, None], channels, axis=1), pcm))
    buffer = BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(pcm.tobytes())
    return buffer.getvalue()
