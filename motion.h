#ifndef MOTION_H
#define MOTION_H

// Samples are 10 ms apart, in milligravities. A shake has two opposite
// impulses. Follow slow changes of orientation so tilting isn't a shake.
struct motion {
    int gravity[3], peak[3];
    int ready, age, quiet;
};

static int shake(struct motion *m, int x, int y, int z)
{
    int sample[3] = {x, y, z};
    int delta[3], energy = 0, dot = 0;
    for (int i = 0; i < 3; ++i) {
        if (!m->ready) m->gravity[i] = sample[i];
        delta[i] = sample[i] - m->gravity[i];
        m->gravity[i] += delta[i] / 10;
        energy += delta[i] * delta[i];
        dot += delta[i] * m->peak[i];
    }
    m->ready = 1;
    if (m->quiet) {
        --m->quiet;
        return 0;
    }
    if (m->age && ++m->age > 45) m->age = 0;
    if (m->age >= 5 && energy > 650 * 650 && dot < -550000) {
        m->age = 0;
        m->quiet = 65;
        return 1;
    }
    if (!m->age && energy > 800 * 800) {
        for (int i = 0; i < 3; ++i) m->peak[i] = delta[i];
        m->age = 1;
    }
    return 0;
}
#endif
