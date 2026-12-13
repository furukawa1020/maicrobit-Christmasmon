#ifndef SANTA_SINGER_H
#define SANTA_SINGER_H

// On-board singing at 7812.5 Hz. Voice: VOICEVOX:ずんだもん
#include <stdint.h>
#include "singer_bank.h"

// Two voices overlap briefly when a fresh syllable interrupts a held one.
struct singer_voice {
    const int8_t *bank;
    unsigned phase, step, age, vibrato;
    int gain;
};
static struct singer_voice singer_voices[2];
static unsigned singer_current;

static void singer_reset(void)
{
    singer_voices[0].gain = singer_voices[1].gain = 0;
    singer_current = 0;
}

static int singer_cycle(const int8_t *wave, unsigned phase)
{
    unsigned i = (phase >> 18) & 63;
    int frac = (phase >> 10) & 255;
    return wave[i] * (256 - frac) + wave[(i + 1) & 63] * frac;
}

static int singer_render(struct singer_voice *v)
{
    unsigned age = v->age++;
    if (age < 320) return v->bank[age];

    // Read 19 phase-aligned snapshots of the vowel, one per 192 samples.
    // Reflect through the stable part of the vowel for extended notes.
    unsigned at = age - 320;
    if (at >= 27 * 192) {
        at -= 18 * 192;
        v->age -= 18 * 192;
    }
    if (at >= 18 * 192) at = 36 * 192 - 1 - at;
    unsigned frame = at / 192;
    int t = (int)(at % 192);
    const int8_t *wave = v->bank + 384 + 64 * frame;
    int a = singer_cycle(wave, v->phase);
    int b = singer_cycle(wave + 64, v->phase);
    int value = (a * (192 - t) + b * t) / (192 * 256);

    // 24-bit phase step. Gradually introduce a 5.4 Hz triangle vibrato
    // (about +/-12 cents) after the singer settles into the note.
    int bend = 0;
    if (age > 1100) {
        int depth = age < 2124 ? (int)age - 1100 : 1024;
        v->vibrato = (v->vibrato + 45) & 65535;
        int triangle = (int)v->vibrato - 32768;
        if (triangle < 0) triangle = -triangle;
        bend = ((triangle - 16384) * depth) / 131072;
    }
    v->phase += v->step + ((int)v->step * bend) / 16384;
    if (age < 384) {
        int fade = (int)age - 320;
        value = (v->bank[age] * (64 - fade) + value * fade) / 64;
    }
    return value;
}

// Set onset once per new syllable, including repetitions. A zero frequency
// releases the voice. Supply 128 or more silent samples before PWM ramp-down.
static uint8_t singer_sample(int hz, int onset)
{
    if (hz > 0 && (onset || !singer_voices[singer_current].gain)) {
        if (hz > 640) hz = 640;
        unsigned row = 0;
        while (row < sizeof singer_splits / sizeof *singer_splits &&
               hz > singer_splits[row]) ++row;
        singer_current ^= 1;
        struct singer_voice *v = &singer_voices[singer_current];
        v->bank = singer_bank[row];
        v->phase = v->age = 0;
        v->vibrato = 16384;
        v->gain = 0;
        v->step = (unsigned)hz * 2147 + (unsigned)hz / 2; // 2^24 / 7812.5
    }
    int mix = 0;
    for (unsigned i = 0; i < 2; ++i) {
        struct singer_voice *v = &singer_voices[i];
        if (hz > 0 && i == singer_current) {
            if (v->gain < 128) ++v->gain;
        } else {
            if (!v->gain) continue;
            --v->gain;
        }
        mix += singer_render(v) * v->gain;
    }
    return (uint8_t)(128 + mix / 128);
}

#endif
