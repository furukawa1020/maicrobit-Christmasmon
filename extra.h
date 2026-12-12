#ifndef SANTA_EXTRA_H
#define SANTA_EXTRA_H

// micro:bit V2. Include after sensor.h and the row/column pin arrays.
// Only the display ISR drives LED pins. All I2C runs on the main thread.
static int touched, touch_us, touch_base;
static volatile int light;
static int temp_c, mag_x, mag_y, mag_z, mag_change, mag_ok;

// P1.04 has a very weak external pull-up. Drive the logo low between
// measurements, release it and time its rise. A finger slows the rise.
static void extra_touch(void)
{
    static int confidence, low_count, warmup;
    uint32_t start = micros();
    P1(0x700 + 4 * 4) = 0; // input, no internal pull
    while (!(P1(0x510) & BIT(4)) && micros() - start < 650) {}
    touch_us = (int)(micros() - start);
    P1(0x700 + 4 * 4) = 3; // drive low again

    // Reject isolated short rise times. Relearn a sustained lower value,
    // including after releasing a finger that was on the logo at startup.
    if (warmup < 10) {
        touch_base = (touch_base * warmup + touch_us) / (warmup + 1);
        ++warmup;
        return;
    }
    if (touch_us < touch_base - 3) {
        if (++low_count == 4) {
            touch_base = touch_us;
            low_count = 0;
        }
    } else {
        low_count = 0;
    }
    if (touch_us < touch_base + touch_base / 8 && !confidence)
        touch_base += (touch_us - touch_base) / 12;
    int threshold = touch_base + (touched ? touch_base / 6 : touch_base / 3) + 4;
    if (touch_us >= threshold) {
        if (confidence < 4) ++confidence;
    } else if (confidence) {
        --confidence;
    }
    if (confidence == 4) touched = 1;
    if (!confidence) touched = 0;
}

// Call in tick() after switching off the old row. Return true to leave
// the display blank this millisecond. As in CODAL NRF52LedMatrix, all
// columns go high and a floating row rises faster under brighter light.
static int extra_light_tick(void)
{
    static unsigned wait, age;
    static int ready;
    if (wait) {
        --wait;
        return 0;
    }
    if (!age) {
        for (int i = 0; i < 5; ++i) {
            unsigned pin = columns[i];
            if (pin < 32) P0(0x508) = BIT(pin);
            else P1(0x508) = BIT(pin - 32);
        }
        P0(0x50C) = BIT(rows[0]);
        P0(0x700 + 4 * rows[0]) = 0; // high impedance, input connected
        age = 1;
        return 1;
    }
    if (!(P0(0x510) & BIT(rows[0])) && age < 11) {
        ++age;
        return 1;
    }
    P0(0x700 + 4 * rows[0]) = 0x303; // normal high-drive row
    int level = (11 - (int)age) * 255 / 10;
    light = ready ? (light + level + 1) / 2 : level;
    ready = 1;
    age = 0;
    wait = 250;
    return 0;
}

// nRF52833 TEMP measures chip temperature, in quarters of a degree.
static void extra_temperature(void)
{
    REG(0x4000C100u) = 0;
    REG(0x4000C000u) = 1;
    uint32_t start = micros();
    while (!REG(0x4000C100u) && micros() - start < 250) {}
    if (REG(0x4000C100u)) {
        int q = (int32_t)REG(0x4000C508u);
        temp_c = (q + (q < 0 ? -2 : 2)) / 4;
    }
    REG(0x4000C004u) = 1;
}

// ST LSM303AGR datasheet sections 6.1.1 and 8.38-8.50. Magnetic axes
// are in sensor coordinates, not a calibrated compass heading.
enum { MAG_ADDR = 0x1E };
static int extra_mag_start(void)
{
    uint8_t id;
    return sensor_id == LSM_ID &&
           sensor_read_regs(MAG_ADDR, 0x4F, &id, 1) && id == 0x40 &&
           sensor_write_reg(MAG_ADDR, 0x62, 0x10) && // block data update
           sensor_write_reg(MAG_ADDR, 0x60, 0x84);   // temp-compensated, 20 Hz
}

static int extra_mag_axis(const uint8_t *p)
{
    int v = (int16_t)(p[0] | (p[1] << 8));
    return v * 3 / 20; // 1.5 mGauss per count = 0.15 uT
}

static void extra_mag_read(void)
{
    uint8_t data[6];
    mag_change = 0;
    if (!sensor_read_regs(MAG_ADDR, 0x68 | 0x80, data, 6)) {
        mag_ok = 0;
        return;
    }
    int *axes[] = {&mag_x, &mag_y, &mag_z};
    for (int i = 0; i < 3; ++i) {
        int value = extra_mag_axis(data + 2 * i);
        int d = value - *axes[i];
        if (d < 0) d = -d;
        if (mag_ok && d > mag_change) mag_change = d;
        *axes[i] = value;
    }
    mag_ok = 1;
}

static int mag_enabled;
static void extra_init(void)
{
    P1(0x50C) = BIT(4);
    P1(0x700 + 4 * 4) = 3;
    extra_temperature();
    mag_enabled = extra_mag_start();
}

static void extra_poll(uint32_t now)
{
    static uint32_t last_temp, last_mag;
    extra_touch();
    if (now - last_mag >= 100 && mag_enabled) {
        last_mag = now;
        extra_mag_read();
        if (!mag_ok) mag_enabled = 0;
    }
    if (now - last_temp >= 2000) {
        last_temp = now;
        extra_temperature();
        if (!mag_enabled) {
            mag_enabled = extra_mag_start();
            last_mag = now;
        }
    }
}

#endif
