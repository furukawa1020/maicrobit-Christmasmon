#ifndef SANTAMON_MELODY_H
#define SANTAMON_MELODY_H

#include <stdint.h>

// One observation every 20 ms. A path may stay on the same note for free
// or change from the best previous state at a fixed cost. This reduces
// Viterbi decoding from O(frames * keys^2) to O(frames * keys).
enum { MAX_BEATS = 250, MAX_NOTES = 36, LOW_KEY = 40, HIGH_KEY = 84,
       KEY_STATES = HIGH_KEY - LOW_KEY + 2, SWITCH_COST = 68 };

static const uint16_t key_hz[] = {
    82,87,92,98,104,110,117,123,131,139,147,156,
    165,175,185,196,208,220,233,247,262,277,294,311,
    330,349,370,392,415,440,466,494,523,554,587,622,
    659,698,740,784,831,880,932,988,1047
};
_Static_assert(sizeof(key_hz)/sizeof(*key_hz) == KEY_STATES-1, "midi table");

struct note { uint8_t start, length, key; };
struct score {
    struct note notes[MAX_NOTES];
    int frames, count, shift;
};
struct decoder {
    // Bit mask per frame: one bit per state that came from a different key.
    uint8_t swaps[MAX_BEATS][(KEY_STATES+7)/8];
    uint8_t best[MAX_BEATS+1], path[MAX_BEATS], cost[KEY_STATES];
    int length, quiet;
};

static void decode_reset(struct decoder *d)
{
    d->length = d->quiet = 0;
    d->best[0] = 0;
    for (int k = 0; k < KEY_STATES; ++k) d->cost[k] = 0;
}

// Q4 pitch relative to key 40. Linear interpolation over one semitone
// resolves sub-semitone vibrato without a floating point logarithm.
static int pitch_units(int hz)
{
    int k = 0;
    if (hz <= key_hz[0]) return 0;
    while (k < KEY_STATES-2 && key_hz[k+1] < hz) ++k;
    if (k == KEY_STATES-2) return 16*k;
    int span = key_hz[k+1] - key_hz[k];
    return 16*k + (16*(hz-key_hz[k]) + span/2) / span;
}

static void decode_push(struct decoder *d, int hz)
{
    if (d->length >= MAX_BEATS || (!d->length && !hz)) return;
    int t = d->length++;
    d->quiet = hz ? 0 : d->quiet+1;
    int observed = pitch_units(hz);
    int winner = 0, best = 999;
    for (int k = 0; k < KEY_STATES; ++k) {
        int cost = d->cost[k];
        if (!(k & 7)) d->swaps[t][k>>3] = 0;
        if (cost > SWITCH_COST) {
            cost = SWITCH_COST;
            d->swaps[t][k>>3] |= 1u << (k&7);
        }
        // State zero is a rest. Limit the influence of octave glitches.
        int err = (k-1)*16 - observed;
        if (err < 0) err = -err;
        if (err > 30) err = 30;
        cost += hz ? (k == 0 ? 30 : err) : (k == 0 ? 0 : 22);
        if (cost < best) { best = cost; winner = k; }
        d->cost[k] = (uint8_t)cost;
    }
    for (int k = 0; k < KEY_STATES; ++k) d->cost[k] -= best;
    d->best[t+1] = (uint8_t)winner;
}

static void decode_notes(struct decoder *d, struct score *s)
{
    int k = d->best[d->length];
    for (int t = d->length-1; t >= 0; --t) {
        d->path[t] = (uint8_t)k;
        if (d->swaps[t][k>>3] & (1u << (k&7))) k = d->best[t];
    }
    int low = HIGH_KEY, high = LOW_KEY;
    s->count = s->frames = 0;
    for (int t = 0; t < d->length && s->count < MAX_NOTES;) {
        int from = t;
        int key = d->path[t];
        while (t < d->length && d->path[t] == key) ++t;
        if (!key || t - from < 4) continue;
        key += LOW_KEY - 1;
        // Rejoin the same pitch across very short rejected outliers.
        if (s->count && s->notes[s->count-1].key == key && from-s->frames <= 3) {
            struct note *last = &s->notes[s->count-1];
            last->length = (uint8_t)(t-last->start);
        } else {
            s->notes[s->count++] = (struct note){from,t-from,key};
        }
        if (key < low) low = key;
        if (key > high) high = key;
        s->frames = t;
    }
    // Preserve intervals, preferring an octave shift. For very wide
    // phrases center the register and clip only the out-of-range notes.
    int shift = 0;
    if (s->count) {
        while (low + high + 2*shift < 122) shift += 12;
        while (low + high + 2*shift > 146) shift -= 12;
        if (high-low <= 16) {
            if (low+shift < 59) shift = 59-low;
            if (high+shift > 75) shift = 75-high;
        } else {
            shift = 67 - (low+high)/2;
        }
    }
    s->shift = shift;
}

static int sing_hz(const struct score *s, int index)
{
    int k = s->notes[index].key + s->shift;
    if (k < 59) k = 59;
    if (k > 75) k = 75;
    return key_hz[k-LOW_KEY];
}

#endif
