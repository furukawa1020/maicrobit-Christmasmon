// Desktop test: gcc -std=c11 -O2 test_pitch.c -lm -o build/test_pitch
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "pitch.h"

static const double tau = 6.283185307179586;
static uint32_t seed = 14327;
static int16_t pcm[PITCH_FRAME];

static double noise(void)
{
    seed = 1664525u * seed + 1013904223u;
    return (int)(seed >> 16) / 32768.0 - 1.0;
}

static int16_t limited(double x)
{
    if (x > 32767) return 32767;
    if (x < -32768) return -32768;
    return (int16_t)round(x);
}

static void check(double expected, double tolerance)
{
    int hz = pitch_detect(pcm);
    if (fabs(hz - expected) > tolerance) {
        fprintf(stderr, "Expected %.2f +/- %.2f Hz, got %d\n", expected, tolerance, hz);
        assert(0);
    }
}

static void tones(void)
{
    for (int hz = 82; hz <= 1047; ++hz) {
        for (int kind = 0; kind < 5; ++kind) {
            pitch_reset();
            double a = 0.67;
            for (int frame = 0; frame < 5; ++frame) {
                for (int i = 0; i < PITCH_FRAME; ++i, a += tau * hz / 8000) {
                    double v = 6000 * sin(a);
                    if (kind == 1) v = 80000 * sin(a); // hard clipping
                    if (kind == 2) v = 1500 * sin(a) + 7500 * sin(2*a + .7)
                                      + 2500 * sin(3*a + .21) + 4000 * sin(4*a - .3);
                    if (kind == 3) v = 6000 * sin(2*a) + 4300 * sin(3*a + .7);
                    if (kind == 4) v = 24000 + 500 * sin(a); // large DC offset
                    pcm[i] = limited(v);
                }
                if (!frame) check(0, 0);
                else check(hz, hz * 0.01);
            }
        }
    }
}

static void melody(void)
{
    const int notes[] = {110, 196, 392, 262, 0, 330, 659, 784, 0, 147};
    double phase = 0;
    pitch_reset();
    for (unsigned n = 0; n < sizeof(notes) / sizeof(notes[0]); ++n) {
        for (int frame = 0; frame < 20; ++frame) {
            double sum = 0;
            for (int i = 0; i < PITCH_FRAME; ++i) {
                double t = (frame * PITCH_FRAME + i) / 8000.0;
                double hz = notes[n] * (1 + 0.025 * sin(tau * 5 * t));
                phase += tau * hz / 8000;
                sum += hz;
                pcm[i] = notes[n] ? limited(6000 * sin(phase) + 2200 * noise()) : 0;
            }
            // The first frame of a new note still overlaps the old note.
            if (frame || !notes[n]) check(sum / PITCH_FRAME, notes[n] * 0.035);
            else (void)pitch_detect(pcm);
        }
    }
}

static void unvoiced(void)
{
    for (int kind = 0; kind < 5; ++kind) {
        pitch_reset();
        for (int frame = 0; frame < 200; ++frame) {
            for (int i = 0; i < PITCH_FRAME; ++i) {
                double t = (frame * PITCH_FRAME + i) / 8000.0;
                double v = 0;
                if (kind == 1) v = 30000;
                if (kind == 2) v = 18000 * noise();
                if (kind == 3) v = 80 * sin(tau * 440 * t);
                if (kind == 4) v = 6000 * sin(tau * 60 * t);
                pcm[i] = limited(v);
            }
            check(0, 0);
        }
    }
}

int main(void)
{
    tones();
    melody();
    unvoiced();
    puts("OK: 82-1047 Hz, clipping, harmonics, missing fundamental, DC, "
         "vibrato, note changes, silence, noise and mains hum");
    return 0;
}
