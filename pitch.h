#ifndef ZUNDA_PITCH_H
#define ZUNDA_PITCH_H

#include <stdint.h>

// One 20 ms frame of 8 kHz PCM plus 12.5 ms of overlap.
enum { PITCH_FRAME = 160, PITCH_HISTORY = 100, PITCH_SIZE = PITCH_FRAME + PITCH_HISTORY };
static int16_t pitch_window[PITCH_SIZE];
static int pitch_prev, pitch_prev2, pitch_ready;

static void pitch_reset(void)
{
    volatile int16_t *p = pitch_window;
    for (int i = 0; i < PITCH_SIZE; ++i) p[i] = 0;
    pitch_prev = pitch_prev2 = pitch_ready = 0;
}

// Return the fundamental in Hz, or zero for silence, uncertain pitch or
// the first frame after a reset. Feed consecutive frames, including rests.
static int pitch_detect(const int16_t *pcm)
{
    for (int i = 0; i < PITCH_HISTORY; ++i)
        pitch_window[i] = pitch_window[PITCH_FRAME + i];

    // Smooth hiss and sharp clipping edges with a three-tap low-pass.
    int sum = 0;
    for (int i = 0; i < PITCH_FRAME; ++i) {
        int v = (pcm[i] + 2 * pitch_prev + pitch_prev2) >> 2;
        pitch_prev2 = pitch_prev;
        pitch_prev = pcm[i];
        pitch_window[PITCH_HISTORY + i] = (int16_t)v;
        sum += v;
    }
    if (!pitch_ready) {
        pitch_ready = 1;
        return 0;
    }

    // Center on the new frame and scale to 12 bits for 32-bit dot products.
    int mean = sum / PITCH_FRAME, peak = 0;
    for (int i = 0; i < PITCH_SIZE; ++i) {
        int v = pitch_window[i] - mean;
        if (v < 0) v = -v;
        if (v > peak) peak = v;
    }
    int shift = 0;
    while ((peak >> shift) > 2047) ++shift;
    int16_t x[PITCH_SIZE];
    for (int i = 0; i < PITCH_SIZE; ++i)
        x[i] = (int16_t)((pitch_window[i] - mean) >> shift);

    int energy = 0;
    for (int i = PITCH_HISTORY; i < PITCH_SIZE; ++i)
        energy += x[i] * x[i];
    if (energy < ((PITCH_FRAME * 100 * 100) >> (2 * shift))) return 0;

    // Normalized square difference (McLeod): 2*dot(x,y)/(x.x+y.y)
    // in Q14. Update the delayed frame's energy by sliding one sample.
    int score[PITCH_HISTORY + 1];
    int total = 2 * energy;
    const int16_t *frame = x + PITCH_HISTORY;
    for (int lag = 1; lag <= PITCH_HISTORY; ++lag) {
        const int16_t *y = frame - lag;
        total += y[0] * y[0] - y[PITCH_FRAME] * y[PITCH_FRAME];
        int dot = 0, norm = total;
        for (int i = 0; i < PITCH_FRAME; ++i)
            dot += frame[i] * y[i];
        while (norm > 65535) {
            norm >>= 1;
            dot >>= 1;
        }
        score[lag] = (dot * 32768) / norm;
    }

    // Interpolate each peak to 1/256 sample. Prefer the shortest period
    // unless a longer one scores substantially better (strong harmonics).
    int best = 0, period = 0;
    for (int lag = 2; lag < PITCH_HISTORY; ++lag) {
        int a = score[lag - 1], b = score[lag], c = score[lag + 1];
        if (b <= a || b < c || b < 8192 || 2*b + a + c <= b/2) continue;
        int delta = (c - a) * 128 / (2 * b - a - c);
        // A parabola underestimates narrow peaks between samples. Apply
        // a cosine curvature correction before comparing octave candidates.
        int gain = (c - a) * delta / 1024;
        int height = b + gain * (4*b - 2*gain) / (2*b + a + c);
        if (height > 16384) height = 16384;
        // Require 75% periodicity. Allow more variation on noisy frames.
        if (height >= 12288 && height > best + 512 + (16384 - best) / 3) {
            best = height;
            period = 256 * lag + delta;
        }
    }
    // 7..99 samples includes E2 through C6.
    if (period < 256 * 7) return 0;
    return (8000 * 256 + period / 2) / period;
}

#endif
