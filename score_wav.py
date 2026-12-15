"""Synthesize a portable PCM recording from arranged notes, without microphone data."""

from io import BytesIO
import wave

from score import PPQ, tempo


RATE = 44100


def render_wav(notes, speed=100):
    import numpy as np

    samples_per_tick = RATE * tempo(speed) / (PPQ * 1_000_000)
    length = round(max((n.end for n in notes), default=0) * samples_per_tick)
    mix = np.zeros(length, dtype=np.float32)
    for n in notes:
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
        mix[start:end] += tone * envelope * (1, .70, .38)[n.channel]

    # Normalize only once after adding the voices, leaving headroom for playback.
    peak = np.max(np.abs(mix), initial=0)
    if peak:
        mix *= 30000 / peak
    pcm = np.rint(mix).astype("<i2")
    buffer = BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(pcm.tobytes())
    return buffer.getvalue()
