// Silent desktop test. gcc -O2 test_singer.c -o build/test_singer.exe -lm
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "singer.h"

static int pcm[7812];

static double correlation(int lag)
{
    double sum = 0;
    for (int i = 600; i < 7500; ++i)
        sum += pcm[i] * pcm[i + lag];
    return sum;
}

// Measure the period over four cycles. Parabolic interpolation of the
// correlation peak allows fractional periods on this low sample rate.
static double pitch(int hz)
{
    const double rate = 7812.5;
    int lag = (int)round(4 * rate / hz);
    double a = correlation(lag - 1), b = correlation(lag), c = correlation(lag + 1);
    assert(b > 0.60 * correlation(0));
    return 4 * rate / (lag + 0.5 * (a - c) / (a - 2 * b + c));
}

int main(void)
{
    singer_reset();
    assert(singer_sample(0, 0) == 128);
    double worst = 0;
    for (int hz = 240; hz <= 640; ++hz) {
        for (int i = 0; i < 7812; ++i)
            pcm[i] = singer_sample(hz, i == 0) - 128;
        double measured = pitch(hz);
        double cents = fabs(1200 * log2(measured / hz));
        if (cents > worst) worst = cents;
        if (hz % 40 == 0) printf("%d Hz -> %.2f Hz\n", hz, measured);
        assert(cents < 5);
        assert(correlation(0) / 6900 > 20 * 20);
    }
    for (int i = 0; i < 128; ++i) singer_sample(0, 0);
    for (int i = 0; i < 500; ++i) assert(singer_sample(0, 0) == 128);
    printf("OK, 401 pitches and release. Worst error %.2f cents\n", worst);
}
