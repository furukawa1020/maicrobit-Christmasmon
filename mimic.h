#ifndef SANTAMON_MIMIC_H
#define SANTAMON_MIMIC_H
#include "pitch.h"
#include "melody.h"
#include "singer.h"

// This path is entirely on the board. Only a note list survives capture.
enum { TUNE_OFF, TUNE_LISTEN, TUNE_SING, TUNE_EMPTY };
static struct score tune;
static struct decoder tracker;
static int tune_phase, tune_wait, tune_peak_us, tune_hz, tune_next, tune_index;
static int tune_floor, tune_guard, tune_good, tune_test, tune_test_result;
static unsigned tune_length, tune_clock, tune_render_us, tune_crc;

static void tune_begin(int floor, int test)
{
    pitch_reset();
    decode_reset(&tracker);
    tune.count = tune.frames = tune.shift = 0;
    tune_phase = TUNE_LISTEN;
    tune_wait = tune_peak_us = tune_hz = tune_good = 0;
    tune_floor = floor < 95 ? 95 : floor > 380 ? 380 : floor;
    tune_guard = test ? 0 : 8;  // let the button click / old sound die away
    tune_test = test;
    tune_test_result = 0;
    tune_render_us = 0;
}

static void tune_rewind(void)
{
    singer_reset();
    tune_phase = TUNE_SING;
    tune_index = -1;
    tune_next = 0;
    tune_clock = 0;
    tune_hz = 0;
    // 7812.5 Hz / 50 frames/s = 625/4 samples per frame.
    tune_length = 128 + (625u * tune.frames + 3) / 4 + 192 + 128;
    tune_crc = 2166136261u;
}

static unsigned tune_sample(unsigned i)
{
    unsigned value;
    if (i < 128) value = i;
    else if (i >= tune_length-128) value = tune_length - 1 - i;
    else {
        unsigned f = (i-128)*4/625;
        int onset = 0;
        if (tune_next < tune.count && f >= tune.notes[tune_next].start) {
            tune_index = tune_next++;
            tune_hz = sing_hz(&tune, tune_index);
            onset = 1;
        }
        if (tune_index >= 0 && f >= (unsigned)tune.notes[tune_index].start +
                tune.notes[tune_index].length) tune_hz = 0;
        value = singer_sample(tune_hz, onset);
    }
    tune_crc = (tune_crc ^ value) * 16777619u;
    return value;
}

// Silent hardware diagnostic. Feed four synthesized notes into the same
// detector and renderer, without using the microphone or the loudspeaker.
static void tune_tones(int16_t *out, unsigned frame)
{
    static const int hz[4] = {196, 247, 294, 392};
    for (unsigned i = 0; i < 160; ++i) {
        if (frame >= 80 || frame%20 >= 15) { out[i] = 0; continue; }
        unsigned p = (160*frame+i) * hz[frame/20] % 8000;
        int saw = p > 4000 ? 8000-(int)p : (int)p;
        out[i] = (int16_t)((saw-2000)*3);
    }
}

static int tune_capture(const int16_t *pcm, int level_now)
{
    if (tune_guard) { --tune_guard; return 0; }
    uint32_t before = micros();
    int16_t artificial[160];
    if (tune_test) {
        tune_tones(artificial, tune_wait);
        pcm = artificial;
    }
    int hz = pitch_detect(pcm);
    if (!tune_test && level_now < tune_floor) hz = 0;
    ++tune_wait;
    tune_hz = hz;
    if (hz) ++tune_good;
    decode_push(&tracker, hz);
    // Reject clicks before starting the actual five-second recording.
    if (tracker.quiet >= 5 && tune_good < 4) {
        decode_reset(&tracker);
        tune_good = 0;
    }
    decode_notes(&tracker, &tune);
    int elapsed = (int)(micros() - before);
    if (elapsed > tune_peak_us) tune_peak_us = elapsed;
    if (tracker.length < MAX_BEATS && tracker.quiet < 35 &&
        (tracker.length || tune_wait < 250)) return 0;
    pitch_reset();
    tune_hz = 0;
    if (!tune.count || tune_good < 7) {
        tune.count = tune.frames = 0;
        tune_wait = 0;
        tune_phase = TUNE_EMPTY;
        if (tune_test) tune_test_result = -1;
        tune_test = 0;
        return 0;
    }
    tune_rewind();
    return 1;
}

// The spare audio payload carries only pitch/score telemetry in this mode.
// Length is bounded by 16 + 3*36 bytes, safely inside a 160 byte frame.
static void tune_packet(uint8_t *p, uint32_t elapsed)
{
    for (int i = 0; i < 160; ++i) p[i] = 0;
    p[0] = 'T'; p[1] = 'U'; p[2] = 'N'; p[3] = '5';
    p[4] = tune_phase;
    unsigned cursor = tune_phase == TUNE_SING ? elapsed/20 : (unsigned)tracker.length;
    p[5] = cursor > MAX_BEATS ? MAX_BEATS : cursor;
    p[6] = tune.count;
    p[7] = (uint8_t)tune.shift;
    p[8] = tune_hz; p[9] = tune_hz >> 8;
    p[10] = tune_peak_us; p[11] = tune_peak_us >> 8;
    p[12] = tune_test;
    for (int i = 0; i < tune.count; ++i) {
        p[16+3*i] = tune.notes[i].start;
        p[17+3*i] = tune.notes[i].length;
        p[18+3*i] = tune.notes[i].key;
    }
}
#endif
