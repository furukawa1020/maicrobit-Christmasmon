// サンタもん, micro:bit V2 (nRF52833). Voice: VOICEVOX:ずんだもん
#include <stdint.h>
#include "voices.h"
#include "motion.h"

#define REG(addr) (*(volatile uint32_t *)(uintptr_t)(addr))
#define BIT(pin) (1u << (pin))
#define P0(offset) REG(0x50000000u + (offset))
#define P1(offset) REG(0x50000300u + (offset))
#define TIMER1(offset) REG(0x40009000u + (offset))
#define TIMER(offset) REG(0x4000A000u + (offset))
#define PWM(offset) REG(0x4001C000u + (offset))
#define UART(offset) REG(0x40002000u + (offset))

extern uint32_t _stack, _bss_start, _bss_end;
void _start(void);
static void tick(void);
static void fault(void) { for (;;) __asm volatile ("wfi"); }

__attribute__((used, section(".vectors")))
const uintptr_t vectors[16 + 10] = {
    [0] = (uintptr_t)&_stack, [1] = (uintptr_t)_start,
    [2] = (uintptr_t)fault, [3] = (uintptr_t)fault,
    // Cortex-M4 MemManage, BusFault and UsageFault vectors are required
    // for the micro:bit V2 DAPLink loader to identify this as a V2 app.
    [4] = (uintptr_t)fault, [5] = (uintptr_t)fault, [6] = (uintptr_t)fault,
    [11] = (uintptr_t)fault, [12] = (uintptr_t)fault, [14] = (uintptr_t)fault,
    [16 + 9] = (uintptr_t)tick, // TIMER1
};

static uint32_t micros(void)
{
    TIMER(0x040) = 1; // capture TIMER2 counter to CC[0]
    return TIMER(0x540);
}

static void delay_us(uint32_t us)
{
    uint32_t start = micros();
    while (micros() - start < us) {}
}

#include "sensor.h"
#include "mic.h"
#include "mimic.h"

// One row per millisecond. The row drive is high, column sinks are low.
static const uint8_t rows[] = {21, 22, 15, 24, 19};
static const uint8_t columns[] = {28, 11, 31, 32 + 5, 30};
static volatile uint32_t milliseconds;
static volatile uint32_t picture;
#define ICON(a,b,c,d,e) ((a) | ((b)<<5) | ((c)<<10) | ((d)<<15) | ((e)<<20))
#include "extra.h"

static void tick(void)
{
    static unsigned row;
    TIMER1(0x140) = 0;
    P0(0x50C) = BIT(rows[row]);
    if (extra_light_tick()) { ++milliseconds; return; }
    row = (row + 1) % 5;
    uint32_t bits = picture >> (5 * row);
    for (int i = 0; i < 5; ++i) {
        unsigned offset = (bits & (16u >> i)) ? 0x50C : 0x508;
        if (columns[i] < 32) P0(offset) = BIT(columns[i]);
        else P1(offset) = BIT(columns[i] - 32);
    }
    P0(0x508) = BIT(rows[row]);
    ++milliseconds;
}

static void display_init(void)
{
    for (int i = 0; i < 5; ++i) {
        P0(0x700 + 4 * rows[i]) = 0x303;
        if (columns[i] < 32) P0(0x700 + 4 * columns[i]) = 3;
        else P1(0x700 + 4 * (columns[i] - 32)) = 3;
    }
    P0(0x700 + 4 * 14) = 12; // A, B: input, pull-up
    P0(0x700 + 4 * 23) = 12;
    // A peripheral timer keeps running while the Cortex core sleeps.
    TIMER1(0x510) = 4;       // 1 MHz
    TIMER1(0x540) = 1000;    // CC[0] at 1 ms
    TIMER1(0x200) = BIT(0);  // compare -> clear
    TIMER1(0x304) = BIT(16); // compare interrupt
    REG(0xE000E100) = BIT(9);
    TIMER1(0x000) = 1;
}

static uint32_t animate(enum clip_id clip, uint32_t ms)
{
    if (clip >= FIRST_QUIP && clip < LIVE) clip = LIVE;
    const uint32_t tree = ICON(4,14,4,31,4);
    const uint32_t gift = ICON(10,4,31,21,31);
    const uint32_t heart = ICON(10,31,31,14,4);
    const uint32_t smile = ICON(0,10,0,17,14);
    const uint32_t star = ICON(4,21,14,21,4);
    const uint32_t note = ICON(7,5,5,29,24);
    switch (clip) {
    case HELLO:
        if (ms < 1300) return ms / 250 % 2 ? star : tree;
        return ms / 180 % 2 ? smile : ICON(0,10,0,14,14);
    case SHAKE1:
        return ms / 250 % 2 ? ICON(10,4,31,21,31) : ICON(0,10,0,4,4);
    case SHAKE2:
        return ms / 150 % 2 ? star : ICON(17,10,4,10,17);
    case SHAKE3:
        return ms / 190 % 2 ? ICON(4,14,21,4,4) : ICON(0,4,14,21,4);
    case A:
        return ms < 1750 ? gift : (ms / 320 % 2 ? ICON(0,10,14,4,0) : heart);
    case B:
        return ms / 256 % 2 ? note : ICON(0,14,10,10,18);
    case SPARK:
        if (ms / 853 % 2) return ms / 213 % 2 ? star : ICON(0,4,14,4,0);
        return ms / 213 % 2 ? note : smile;
    case DIZZY:
        return ms / 180 % 2 ? ICON(31,17,23,16,31) : ICON(31,1,29,17,31);
    case ANGRY:
        return ms / 300 % 2 ? ICON(17,10,0,14,17) : ICON(17,10,0,14,14);
    case PAT: case CALM:
        return ms / 270 % 2 ? heart : ICON(0,10,14,4,0);
    case LISTEN1: case LISTEN2: case LIVE:
        return ms / 170 % 2 ? smile : ICON(0,10,0,14,14);
    case SLEEPY:
        return ms / 500 % 2 ? ICON(0,0,27,0,4) : ICON(7,2,4,8,28);
    case MAGIC:
        return ms / 150 % 2 ? star : ICON(0,4,14,4,0);
    default: {
        // A steady tree with two independently twinkling snowflakes.
        unsigned frame = ms / 360;
        return tree | (frame % 3 == 1 ? ICON(1,0,0,0,0) : 0)
                    | (frame % 4 == 2 ? ICON(0,0,16,0,0) : 0);
    }
    }
}

// PWM0 EasyDMA reads RAM while the next half is expanded from flash.
// 512 samples give the main loop ~65 ms to replenish each half.
enum { HALF = 512 };
static uint16_t samples[2][HALF] __attribute__((aligned(4)));
static enum clip_id playing;
static uint32_t position, started;
static unsigned finished;
static uint8_t live_audio[96 * 1024] __attribute__((aligned(4)));
static uint32_t live_received, live_length, cooldown;
static int predictor, step_index;
static int auto_playing, stopping, hosted, probe_frame, probe_level;
static unsigned auto_request;
static uint32_t quiet_until;
static int arm_tune;

static void stop_auto(void)
{
    auto_request = 0;
    if (auto_playing && !stopping) {
        stopping = 1;
        PWM(0x004) = 1;
    }
}

static unsigned decode_sample(void)
{
    unsigned packed = clips[playing].data[position / 2];
    unsigned code = (packed >> ((position & 1) * 4)) & 15;
    int delta = ((int)(2 * (code & 7) + 1) * steps[step_index]) >> 3;
    predictor += (code & 8) ? -delta : delta;
    if (predictor < 0) predictor = 0;
    if (predictor > 65535) predictor = 65535;
    step_index += changes[code & 7];
    if (step_index < 0) step_index = 0;
    if (step_index > 88) step_index = 88;
    return (unsigned)predictor >> 8;
}

// During unsolicited speech only, make room for the microphone once
// per 12 SAADC frames. Smooth transitions avoid a step in the waveform.
static unsigned make_space(unsigned value)
{
    unsigned phase = position % 1875; // exactly 240 ms at 7812.5 Hz
    if (phase < 1680) return value;
    int gain = phase < 1712 ? 1712 - phase : phase > 1843 ? phase - 1843 : 0;
    return 128 + ((int)value - 128) * gain / 32;
}

static uint32_t clip_length(void)
{
    return playing == LIVE ? live_length : clips[playing].len;
}

static void refill(unsigned half)
{
    uint32_t before = micros();
    for (unsigned i = 0; i < HALF; ++i) {
        unsigned value = 0;
        // Apply the same full-range gain after decoding both sources.
        // Leave idle padding at zero and apply the microphone dip last.
        if (playing == LIVE && tune_phase == TUNE_SING) {
            if (position < tune_length) value = speaker_duty[tune_sample(position++)];
        } else if (playing == LIVE) {
            if (position < live_received) value = speaker_duty[live_audio[position++]];
        } else if (position < clips[playing].len) {
            value = speaker_duty[decode_sample()];
            if (auto_playing && mic_enabled) value = make_space(value);
            ++position;
        }
        samples[half][i] = 0x8000u | value; // falling edge
    }
    if (tune_phase == TUNE_SING) {
        unsigned us = micros() - before;
        if (us > tune_render_us) tune_render_us = us;
    }
    __asm volatile ("dmb" ::: "memory");
}

static void audio_init(void)
{
    playing = IDLE;
    P0(0x50C) = BIT(0);
    P0(0x700) = 0x303; // speaker P0.00, high drive
    PWM(0x560) = 0;
    PWM(0x508) = 256;
    PWM(0x50C) = 0;
    PWM(0x510) = 0;
    PWM(0x200) = BIT(4); // LOOPSDONE -> STOP
    for (unsigned i = 0; i < 2; ++i) {
        PWM(0x520 + i*32) = (uintptr_t)samples[i];
        PWM(0x524 + i*32) = HALF;
        PWM(0x528 + i*32) = 3; // hold each sample for four periods
    }
}

static void play(enum clip_id clip)
{
    playing = clip;
    started = milliseconds;
    predictor = step_index = 0;
    position = 0;
    refill(0);
    refill(1);
    PWM(0x104) = PWM(0x110) = PWM(0x114) = PWM(0x11C) = 0;
    PWM(0x528) = PWM(0x548) = 7;
    PWM(0x514) = (clip_length() + 2 * HALF - 1) / (2 * HALF);
    PWM(0x500) = 1;
    PWM(0x008) = 1;
}

static void service_audio(void)
{
    if (playing == IDLE) return;
    if (PWM(0x104)) {
        PWM(0x500) = 0;
        if (PWM(0x11C) && position == clip_length()) ++finished;
        quiet_until = milliseconds + (stopping || !auto_playing ? 4700 : 1300);
        cooldown = milliseconds + (auto_playing ? 25 : 430);
        if (tune_phase == TUNE_SING) tune_phase = TUNE_OFF;
        auto_playing = stopping = 0;
        playing = IDLE;
        return;
    }
    for (unsigned i = 0; i < 2; ++i) {
        if (PWM(0x110 + 4*i)) {
            PWM(0x110 + 4*i) = 0;
            refill(i);
        }
    }
}

#include "link.h"

static int buttons(void)
{
    // A alone arms pitch capture after 600 ms. A short press still
    // gives a present. A+B greets or toggles the mic as before.
    static int keys, age, fired, released;
    uint32_t pins = ~P0(0x510);
    int v = ((pins >> 14) & 1) | (((pins >> 23) & 1) << 1);
    if (v) {
        released = 0;
        if (!fired) keys |= v;
        if (age < 150) ++age;
        if (keys == 3 && v == 3 && !fired && age >= 130) {
            fired = 1;
            return 'm';
        }
        if (keys == 1 && !fired && age >= 60) {
            fired = 1;
            return 'Y';
        }
        if (keys == 2 && !fired && age >= 7) {
            fired = 1;
            return 'b';
        }
    } else if (keys && ++released >= 3) {
        int action = fired ? 0 : keys == 3 ? 'h' : keys == 1 ? 'a' : 'b';
        released = keys = age = fired = 0;
        return action;
    }
    return 0;
}

static int due(uint32_t now, uint32_t deadline)
{
    return (int32_t)(now - deadline) >= 0;
}

static int speech_frame(int16_t *pcm, uint32_t now)
{
    static int noise, active, silent, count;
    int sum = 0;
    if (pcm) {
        for (unsigned i = 0; i < MIC_FRAME; ++i)
            sum += pcm[i] < 0 ? -pcm[i] : pcm[i];
    }
    level = sum / MIC_FRAME;
    if (tune_phase || arm_tune) {
        listening = active = silent = count = 0;
        if (tune_phase == TUNE_SING && tune_test) {
            uint32_t before = micros();
            unsigned end = tune_clock + HALF;
            while (tune_clock < end && tune_clock < tune_length)
                (void)tune_sample(tune_clock++);
            unsigned us = micros() - before;
            if (us > tune_render_us) tune_render_us = us;
            if (tune_clock == tune_length) {
                tune_test_result = tune.count == 4 && tune.notes[0].key == 55 &&
                    tune.notes[1].key == 59 && tune.notes[2].key == 62 &&
                    tune.notes[3].key == 67 && tune_crc != 0 ? 1 : -1;
                tune_phase = tune_test = 0;
                cooldown = now + 450;
            }
        } else if (tune_phase == TUNE_LISTEN && (pcm || tune_test)) {
            if (tune_capture(pcm,level)) {
                started = now;
                if (!tune_test) {
                    live_length = tune_length;
                    play(LIVE);
                }
            }
        } else if (tune_phase == TUNE_EMPTY && ++tune_wait >= 75) {
            tune_phase = 0;
            cooldown = now + 300;
        }
        quiet_until = now + 4700;
        return 0;
    }
    if (auto_playing && pcm && ++probe_frame == 12) {
        // Playback begins just after an ADC frame boundary. Wait for
        // speaker ring-down, then measure 226..234 ms of the quiet slot.
        probe_frame = 0;
        sum = 0;
        // A constant PWM duty still couples into the on-board ADC. Both
        // timers share a clock, so its waveform repeats every 16 samples.
        for (int i = 48; i < 64; ++i) {
            int bias = (pcm[i] + pcm[i+16] + pcm[i+32] + pcm[i+48]) / 4;
            for (int j = i; j < i + 64; j += 16) {
                int residual = pcm[j] - bias;
                sum += residual < 0 ? -residual : residual;
            }
        }
        probe_level = sum / 64;
        if (probe_level > 270 && probe_level > threshold * 4 / 5)
            stop_auto();
    }
    if (playing != IDLE || !pcm || thinking || receiving || !due(now, cooldown)) {
        listening = active = silent = count = 0;
        return 0;
    }
    if (!noise) noise = 90;
    threshold = noise * 3 + 70;
    if (threshold < 250) threshold = 250;
    if (!listening && level < threshold) noise += (level - noise) / 16;
    if (level > threshold) {
        if (active < 1000) ++active;
        silent = 0;
    } else {
        if (silent < 50) ++silent;
        if (!listening && active) --active;
    }
    if (active >= 4) listening = 1;
    if (listening && (++count >= 500 || silent >= 25)) {
        int answer = active >= 7 && count < 500 && !linked;
        if (count >= 500 && level > noise) noise = level;
        listening = active = silent = count = 0;
        return answer;
    }
    return 0;
}

static int next_shake, burst;
static uint32_t last_shake;
static enum clip_id pending;
static void shaken(uint32_t now)
{
    if (now - last_shake > 8000) burst = 0;
    last_shake = now;
    ++shakes;
    if (burst < 6) ++burst;
    mood = burst >= 5 ? 3 : burst >= 3 ? 2 : 1;
    if (burst == 5) pending = ANGRY;
    if (burst == 3) pending = DIZZY;
    if (burst <= 2 && pending == IDLE && (playing == IDLE || playing == HELLO || auto_playing)) {
        pending = (enum clip_id)(SHAKE1 + next_shake);
        next_shake = (next_shake + 1) % 3;
    }
}

static uint32_t mic_icon_until, last_magic;
static int dark, was_lit;
static void interact(int action, uint32_t now)
{
    static int prev_touch, turns, next_bells;
    if (action == 'm' || action == 'U' || action == 'M') {
        if (action == 'M' || (action == 'm' && mic_enabled)) mic_off();
        else mic_init();
        mic_icon_until = now + 900;
        cooldown = now + 500;
    }
    if (burst && now - last_shake > 8000) {
        mood = burst = 0;
        if (pending == DIZZY || pending == ANGRY) pending = IDLE;
    }
    if (touched && !prev_touch && action == 0) action = 'p';
    prev_touch = touched;
    if (action == 'C' || action == 'M' || (action == 'm' && !mic_enabled) ||
        ((tune_phase || arm_tune) && (action == 'a' || action == 'b' || action == 'Y'))) {
        arm_tune = 0;
        if (tune_phase == TUNE_SING && playing == LIVE) {
            stopping = 1;
            PWM(0x004) = 1;
        } else {
            if (tune_phase == TUNE_LISTEN) tune.count = 0;
            tune_phase = 0;
        }
        tune_test = 0;
        pitch_reset();
        quiet_until = now + 4700;
        cooldown = now + 450;
        return;
    }
    if (!tune_phase && (action == 'Y' || action == 'P' || action == 'D')) {
        if (receiving || thinking || (playing != IDLE && !auto_playing)) return;
        stop_auto();
        pending = IDLE;
        arm_tune = action;
    }
    if (arm_tune && playing == IDLE) {
        quiet_until = now + 4700;
        if (arm_tune == 'P' && tune.count) {
            tune_rewind();
            live_length = tune_length;
            play(LIVE);
        } else if (arm_tune == 'D' || (arm_tune == 'Y' && mic_enabled)) {
            tune_begin(threshold/2, arm_tune == 'D');
        } else {
            tune_wait = 0;
            tune_phase = TUNE_EMPTY;
        }
        arm_tune = 0;
    }
    if (arm_tune || tune_phase) return;
    if (action) {
        stop_auto();
        quiet_until = now + 4700;
        if (!linked && action == 'm' && mic_enabled) hosted = 0;
    }
    if (action && mood == 4) mood = 0;
    if (action == 's') shaken(now);
    if (action == 'p') {
        pending = mood >= 2 ? CALM : PAT;
        burst = mood = 0;
    }
    if (action == 'a') pending = A;
    if (action == 'b' || action == 'k' || action == 'j') {
        if (action != 'b') thinking = 0;
        pending = (action == 'j' || (action == 'b' && next_bells)) ? B : SPARK;
        next_bells = pending == SPARK;
    }
    if (action == 'h') pending = HELLO;
    if (action == 'l' && pending == IDLE && mood < 2)
        pending = turns++ % 2 ? LISTEN2 : LISTEN1;
    if (light > 55) {
        was_lit = 1;
        dark = 0;
        if (mood == 4) mood = 0;
    } else if (light < 10 && was_lit && !mood && ++dark >= 350) {
        if (playing == IDLE && pending == IDLE && !linked && !listening) {
            mood = 4;
            pending = SLEEPY;
        }
        was_lit = dark = 0;
    } else if (light >= 10) dark = 0;
    if (mag_change > 135 && now - last_magic > 12000 && playing == IDLE &&
        !thinking && !listening && !mood && pending == IDLE) {
        pending = MAGIC;
        last_magic = now;
    }
    if (pending != IDLE && playing == IDLE && !receiving && !thinking) {
        play(pending);
        pending = IDLE;
    }
}

// The PC chooses shuffled lines when connected. On battery the board
// uses its own rotation. Never queue a line behind a human interaction.
static void chatter(uint32_t now)
{
    static unsigned next, count, song;
    unsigned request = auto_request;
    auto_request = 0;
    // With the microphone off, only an explicit USB request can start a clip.
    // Standalone mode keeps the existing quiet switch (hold A+B).
    if (!mic_enabled && (!linked || !request)) return;
    if (tune_phase || arm_tune || playing != IDLE || pending != IDLE || listening ||
        thinking || receiving || mood >= 2 || !due(now, cooldown)) return;
    if (mic_enabled && level > threshold * 2 / 3) {
        quiet_until = now + 3000;
        return;
    }
    if (linked) {
        if (!request) return;
    } else {
        if (hosted || !due(now, quiet_until)) return;
        if (++count == 4) {
            count = 0;
            request = song++ % 2 ? B : SPARK;
        } else {
            request = FIRST_QUIP + next;
            next = (next + 7) % (LIVE - FIRST_QUIP);
        }
    }
    auto_playing = 1;
    probe_frame = probe_level = 0;
    play((enum clip_id)request);
}

static uint32_t face(uint32_t now)
{
    if (tune_phase == TUNE_EMPTY) return ICON(17,10,4,10,17);
    if (tune_phase == TUNE_LISTEN) {
        if (!tune_hz) return now/300%2 ? ICON(7,5,5,29,24) : ICON(0,4,14,4,0);
        int height = (pitch_units(tune_hz)/16 - 5)/7;
        if (height < 0) height = 0;
        if (height > 4) height = 4;
        return (31u << (5*(4-height))) | (1u << (20 + tune.count%5));
    }
    if (tune_phase == TUNE_SING) return animate(SPARK, now-started);
    if (!due(now,mic_icon_until)) return mic_enabled ? ICON(0,1,2,20,8) : ICON(17,10,4,10,17);
    if (playing != IDLE) return animate(playing, now - started);
    if (receiving || thinking) return ICON(0,0,16,0,0) | (now/240%3 >= 1 ? ICON(0,0,4,0,0) : 0)
                                             | (now/240%3 == 2 ? ICON(0,0,1,0,0) : 0);
    if (listening) return level > threshold ? ICON(4,14,31,14,4) : ICON(0,4,14,4,0);
    if (mood == 3) return ICON(17,10,0,14,17);
    if (mood == 2) return animate(DIZZY,now/2);
    if (mood == 4) return ICON(0,0,27,0,4);
    // Tip sideways for a wink.
    if (x > 760 || x < -760) return ICON(0,2,24,17,14);
    return animate(IDLE,now);
}

void _start(void)
{
    for (volatile uint32_t *p = &_bss_start; p < &_bss_end; ++p) *p = 0;
    TIMER(0x508) = 3;
    TIMER(0x510) = 4;
    TIMER(0x000) = 1;
    REG(0x40000000u) = 1;
    uint32_t start_clock = micros();
    while (!REG(0x40000100u) && micros() - start_clock < 10000) {}
    display_init();
    audio_init();
    serial_init();
    sensor_init();
    extra_init();
    mic_init();
    pending = IDLE;
    play(HELLO);
    static struct motion motion;
    static int16_t pcm[MIC_FRAME];
    unsigned errors = 0;
    uint32_t last = milliseconds, last_frame = last;
    int action = 0;
    for (;;) {
        __asm volatile ("wfi");
        service_audio();
        uint32_t now = milliseconds;
        int c = serial_command(now);
        if (c=='s' || c=='h' || c=='a' || c=='b' || c=='p' || c=='M' || c=='U' ||
            c=='k' || c=='j' || c=='Y' || c=='C' || c=='P' || c=='D')
            action = c;
        int fresh = mic_poll(pcm);
        if (fresh || (!mic_enabled && now - last_frame >= 20)) {
            last_frame = now;
            int16_t *data = fresh ? pcm : (int16_t *)0;
            if (speech_frame(data,now) && !action) action = 'l';
            stream_frame(data);
            // The 20 ms timer also services USB playback when the ADC is off.
            if (!action) chatter(now);
        }
        if (now - last < 10) continue;
        last = now;
        int key = buttons();
        if (key) action = key;
        if (sensor_read(&x, &y, &z)) {
            errors = 0;
            if (shake(&motion, x, y, z) && !action) action = 's';
        } else if (++errors >= 100 && playing == IDLE && !receiving) {
            errors = motion.ready = 0;
            sensor_init();
        }
        extra_poll(now);
        interact(action, now);
        action = 0;
        picture = face(now);
    }
}
