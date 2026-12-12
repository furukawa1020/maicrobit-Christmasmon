#ifndef ZUNDA_MIC_H
#define ZUNDA_MIC_H

// micro:bit V2: RUN_MIC (P0.20) powers both the MEMS microphone and its
// red indicator. MIC_IN (P0.05 / AIN3) is biased near the middle of 150 mV.
// Uses SAADC, TIMER0 and PPI channels 0 and 1. No additional IRQ needed.
// https://docs.nordicsemi.com/r/bundle/ps_nrf52833/page/saadc.html
#define MIC_ADC(offset) REG(0x40007000u + (offset))
#define MIC_TIMER(offset) REG(0x40008000u + (offset))
#define MIC_PPI(offset) REG(0x4001F000u + (offset))

enum { MIC_FRAME = 160, MIC_RAW = 4 * MIC_FRAME, MIC_HISTORY = 48 };
static int16_t mic_buf[2][MIC_HISTORY + MIC_RAW] __attribute__((aligned(4)));
static int mic_enabled, mic_bias, mic_clips;
static int mic_next, mic_settle, mic_dc;

static int mic_wait(unsigned event)
{
    uint32_t start = micros();
    while (!MIC_ADC(event))
        if (micros() - start > 3000) return 0;
    MIC_ADC(event) = 0;
    return 1;
}

static void mic_off(void)
{
    MIC_PPI(0x508) = BIT(0) | BIT(1);
    MIC_TIMER(0x004) = 1;
    MIC_TIMER(0x010) = 1; // SHUTDOWN
    P0(0x50C) = BIT(20);
    if (MIC_ADC(0x500)) {
        MIC_ADC(0x114) = 0;
        MIC_ADC(0x008) = 1;
        mic_wait(0x114);
        MIC_ADC(0x500) = 0;
    }
    mic_enabled = mic_bias = mic_clips = 0;
    mic_dc = 0;
    for (unsigned b = 0; b < 2; ++b) {
        volatile int16_t *p = mic_buf[b];
        for (unsigned i = 0; i < MIC_HISTORY + MIC_RAW; ++i) p[i] = 0;
    }
}

static void mic_init(void)
{
    if (mic_enabled) return;
    P0(0x700 + 4 * 5) = 2;      // analog input, disconnect digital buffer
    P0(0x700 + 4 * 20) = 0x303; // H0H1 high drive for mic and indicator
    P0(0x508) = BIT(20);
    MIC_ADC(0x510) = 4;                     // AIN3
    MIC_ADC(0x514) = 0;
    MIC_ADC(0x518) = (7u << 8) | (2u << 16); // gain 4, internal 0.6 V, 10 us
    MIC_ADC(0x5F0) = 2;                     // 12 bits
    MIC_ADC(0x5F4) = 0;
    MIC_ADC(0x5F8) = 0;
    MIC_ADC(0x500) = 1;
    MIC_ADC(0x110) = 0;
    MIC_ADC(0x00C) = 1; // calibrate offset
    if (!mic_wait(0x110)) { mic_off(); return; }

    // TIMER0.COMPARE0 -> SAMPLE at 16 MHz / 500 = 32 kHz.
    // SAADC.END -> START immediately starts the other EasyDMA buffer.
    MIC_TIMER(0x00C) = 1; // clear counter
    MIC_TIMER(0x510) = 0;
    MIC_TIMER(0x540) = 500;
    MIC_TIMER(0x200) = BIT(0);
    MIC_PPI(0x510) = 0x40008140u;
    MIC_PPI(0x514) = 0x40007004u;
    MIC_PPI(0x518) = 0x40007104u;
    MIC_PPI(0x51C) = 0x40007000u;
    mic_settle = 5; // discard the first 100 ms as the bias settles
    mic_next = 0;
    MIC_ADC(0x100) = MIC_ADC(0x104) = 0;
    MIC_ADC(0x62C) = (uintptr_t)&mic_buf[0][MIC_HISTORY];
    MIC_ADC(0x630) = MIC_RAW;
    MIC_ADC(0x000) = 1;
    if (!mic_wait(0x100)) { mic_off(); return; }
    MIC_ADC(0x62C) = (uintptr_t)&mic_buf[1][MIC_HISTORY];
    MIC_PPI(0x504) = BIT(0) | BIT(1);
    MIC_TIMER(0x000) = 1;
    mic_enabled = 1;
}

// Call at least once per 20 ms. Return one frame of signed 8 kHz PCM.
static int mic_poll(int16_t *out)
{
    if (!mic_enabled || !MIC_ADC(0x104) || !MIC_ADC(0x100)) return 0;
    MIC_ADC(0x104) = MIC_ADC(0x100) = 0;
    int16_t *src = mic_buf[mic_next];
    MIC_ADC(0x62C) = (uintptr_t)&src[MIC_HISTORY];
    mic_next ^= 1;
    __asm volatile ("dmb" ::: "memory");
    for (int i = 0; i < MIC_HISTORY; ++i)
        mic_buf[mic_next][i] = src[MIC_RAW + i];

    // 49-tap Hamming low-pass, cutoff 3410 Hz at 32 kHz, Q14 coefficients.
    // Fold the symmetric taps and only calculate every fourth sample.
    static const int16_t coeff[] = {
        -6, 6, 19, 28, 27, 7, -31, -74, -97, -73, 8, 127,
        230, 251, 137, -105, -401, -610, -577, -193, 546, 1516, 2494, 3218
    };
    mic_clips = 0;
    for (int i = 0; i < MIC_FRAME; ++i) {
        const int16_t *p = src + 4*i + 3;
        int sum = 3490 * p[24];
        for (int j = 0; j < 24; ++j)
            sum += coeff[j] * (p[j] + p[MIC_HISTORY - j]);
        int value = sum >> 9; // 32 PCM units per ADC step
        int sample = value - mic_dc;
        mic_dc += (sample + 8) >> 4; // DC blocker, about 82 Hz
        if (sample > 32767) { sample = 32767; ++mic_clips; }
        if (sample < -32768) { sample = -32768; ++mic_clips; }
        out[i] = mic_settle ? 0 : (int16_t)sample;
    }
    mic_bias = mic_dc >> 5;
    if (mic_settle) { --mic_settle; return 0; }
    return 1;
}

#endif
