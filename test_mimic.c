// Test the same capture -> decoder -> singer path used by the board.
#include <stdint.h>
#include <assert.h>
#include <math.h>
#include <stdio.h>

static uint32_t micros(void) { static unsigned clock; return ++clock; }
#include "mimic.h"

static void check_render(void)
{
    uint8_t frame[160];
    tune_packet(frame, 80);
    assert(frame[4] == 2 && frame[5] == 4 && frame[6] == tune.count);
    for (unsigned i = 0; i < tune_length; ++i) {
        unsigned sample = tune_sample(i);
        assert(sample <= 255);
        if (!i || i+1 == tune_length) assert(sample == 0);
    }
    assert(tune_crc != 0);
}

int main(void)
{
    int16_t raw[160] = {0};
    tune_begin(100,1);
    for (int i = 0; i < 130 && tune_phase == TUNE_LISTEN; ++i)
        tune_capture(0,0);
    assert(tune_phase == TUNE_SING && tune.count == 4);
    static const int expected[] = {55,59,62,67};
    for (int i = 0; i < 4; ++i) {
        const struct note *n = tune.notes+i;
        printf("%d / %d / MIDI %d -> %d Hz\n",n->start,n->length,n->key,sing_hz(&tune,i));
        assert(n->key == expected[i] && n->length >= 13 && n->length <= 16);
    }
    check_render();
    unsigned first = tune_crc;
    printf("Hardware test reference hash %u\n",first & 0x7fffffff);
    tune_rewind();
    check_render();
    assert(first == tune_crc);
    tune_begin(100,0);
    for (int i = 0; i < 258; ++i) tune_capture(raw,0);
    assert(tune_phase == TUNE_EMPTY && !tune.count);
    // Continuous, legato, wavering voice, no silence between notes.
    int notes[] = {220, 247, 262, 330, 294, 262, 247, 220};
    double phase = 0;
    tune_begin(110,0);
    for (int t=0; t<200 && tune_phase==TUNE_LISTEN; ++t) {
        int k = t < 8 || t >= 136 ? 0 : notes[(t-8)/16];
        for (int i=0; i<160; ++i) {
            phase += 6.28318530718*k*(1+.018*sin(.57*t))/8000;
            raw[i] = k ? (int16_t)(3000*sin(phase)+5000*sin(2*phase)) : 0;
        }
        tune_capture(raw,k ? 2500 : 0);
    }
    assert(tune_phase == TUNE_SING && tune.count == 8);
    for (int i = 0; i < tune.count; ++i)
        assert(key_hz[tune.notes[i].key-LOW_KEY] == notes[i]);
    check_render();
    tune_begin(250,0);
    // Eight guard frames and one warm-up frame precede the voiced phrase.
    for (int t=0; t<259; ++t) {
        for (int i=0; i<160; ++i)
            raw[i]=(int16_t)(5000*sin(6.28318530718*400*i/8000));
        tune_capture(raw,3000);
    }
    assert(tune_phase == TUNE_SING && tune.count == 1 && tune.frames == 250);
    check_render();
    puts("OK: self-test, identical replay, silence, vibrato, eight notes, five-second limit");
    return 0;
}
