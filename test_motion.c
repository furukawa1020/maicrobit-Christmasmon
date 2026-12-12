// Desktop regression tests for the 100 Hz gesture recognizer.
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "motion.h"

int main(void)
{
    struct motion m = {0};
    for (int i = 0; i < 500; ++i) {
        // Noise and a gradual change of orientation.
        int x = (int)(1000 * sin(i * 0.015));
        int z = (int)(1000 * cos(i * 0.015));
        assert(shake(&m, x, i % 7 - 3, z) == 0);
    }
    for (int axis = 0; axis < 3; ++axis) {
        struct motion test = {0};
        int count = 0;
        for (int i = 0; i < 140; ++i) {
            int v[3] = {0,0,1000};
            if (i >= 25 && i < 65)
                v[axis] += (int)(1250 * sin((i-25) * 0.314159));
            count += shake(&test, v[0], v[1], v[2]);
        }
        assert(count == 1);
    }
    struct motion tap = {0};
    for (int i = 0; i < 120; ++i)
        assert(!shake(&tap, 0, i == 50 ? 1500 : 0, 1000));
    puts("OK: slow tilt, noise, X/Y/Z shake, cooldown, single tap");
}
