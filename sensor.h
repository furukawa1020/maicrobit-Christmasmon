#ifndef MICROBIT_V2_SENSOR_H
#define MICROBIT_V2_SENSOR_H

#include <stdint.h>

// micro:bit V2 internal I2C. Define delay_us(uint32_t) before including this file.
// https://tech.microbit.org/hardware/i2c/?board-version=v2
// https://tech.microbit.org/hardware/schematic/
#define SENSOR_P0(offset) (*(volatile uint32_t *)(0x50000000u + (offset)))
#define SENSOR_SET SENSOR_P0(0x508)
#define SENSOR_CLR SENSOR_P0(0x50C)
#define SENSOR_IN  SENSOR_P0(0x510)
#define SENSOR_SCL (1u << 8)
#define SENSOR_SDA (1u << 16)

enum { LSM_ADDR = 0x19, LSM_ID = 0x33, FXOS_ADDR = 0x1F, FXOS_ID = 0xC7 };
static uint8_t sensor_id;

static int sensor_clock_high(void)
{
    SENSOR_SET = SENSOR_SCL;
    for (int i = 0; i < 50; ++i) {
        delay_us(1);
        if (SENSOR_IN & SENSOR_SCL) {
            delay_us(1);
            return 1;
        }
    }
    return 0; // Bounded clock stretching, even if the bus is stuck.
}

static int sensor_start(void)
{
    SENSOR_SET = SENSOR_SDA;
    delay_us(2);
    if (!sensor_clock_high() || !(SENSOR_IN & SENSOR_SDA)) return 0;
    SENSOR_CLR = SENSOR_SDA;
    delay_us(2);
    SENSOR_CLR = SENSOR_SCL;
    delay_us(1);
    return 1;
}

static void sensor_stop(void)
{
    SENSOR_CLR = SENSOR_SCL;
    delay_us(1);
    SENSOR_CLR = SENSOR_SDA;
    delay_us(2);
    sensor_clock_high();
    SENSOR_SET = SENSOR_SDA;
    delay_us(3);
}

// Release SDA to receive a bit, send a one, or NACK the last byte.
static int sensor_bit(int release)
{
    if (release) SENSOR_SET = SENSOR_SDA;
    else SENSOR_CLR = SENSOR_SDA;
    delay_us(2);
    if (!sensor_clock_high()) return -1;
    int level = (SENSOR_IN & SENSOR_SDA) != 0;
    SENSOR_CLR = SENSOR_SCL;
    delay_us(1);
    return level;
}

static int sensor_send(uint8_t value)
{
    for (int mask = 0x80; mask; mask >>= 1)
        if (sensor_bit(value & mask) < 0) return 0;
    return sensor_bit(1) == 0; // ACK
}

static int sensor_write_reg(uint8_t addr, uint8_t reg, uint8_t value)
{
    int ok = sensor_start() && sensor_send(addr << 1)
          && sensor_send(reg) && sensor_send(value);
    sensor_stop();
    return ok;
}

static int sensor_read_regs(uint8_t addr, uint8_t reg, uint8_t *dest, int count)
{
    int ok = sensor_start() && sensor_send(addr << 1) && sensor_send(reg)
          && sensor_start() && sensor_send((addr << 1) | 1);
    for (int i = 0; ok && i < count; ++i) {
        int value = 0;
        for (int j = 0; j < 8; ++j) {
            int bit = sensor_bit(1);
            if (bit < 0) { ok = 0; break; }
            value = (value << 1) | bit;
        }
        if (ok) ok = sensor_bit(i == count - 1) >= 0;
        dest[i] = (uint8_t)value;
    }
    sensor_stop();
    return ok;
}

static uint8_t sensor_init(void)
{
    sensor_id = 0;
    // Output with input connected, pull-up, S0D1 open drain.
    const uint32_t config = 1u | (3u << 2) | (6u << 8);
    SENSOR_SET = SENSOR_SCL | SENSOR_SDA;
    SENSOR_P0(0x700 + 4 * 8) = config;
    SENSOR_P0(0x700 + 4 * 16) = config;
    delay_us(10000);

    // Recover if the CPU reset during a previous read.
    if (!(SENSOR_IN & SENSOR_SDA)) {
        for (int i = 0; i < 9 && !(SENSOR_IN & SENSOR_SDA); ++i)
            if (sensor_bit(1) < 0) break;
        sensor_stop();
    }

    uint8_t id;
    if (sensor_read_regs(LSM_ADDR, 0x0F, &id, 1) && id == LSM_ID) {
        // LSM303AGR: power-down, unfiltered output, BDU, +/-4g, 100 Hz XYZ.
        if (!sensor_write_reg(LSM_ADDR, 0x20, 0x07)
         || !sensor_write_reg(LSM_ADDR, 0x21, 0x00)
         || !sensor_write_reg(LSM_ADDR, 0x23, 0x90)
         || !sensor_write_reg(LSM_ADDR, 0x24, 0x00) // No stale FIFO on warm reset.
         || !sensor_write_reg(LSM_ADDR, 0x20, 0x57)) return 0;
    } else if (sensor_read_regs(FXOS_ADDR, 0x0D, &id, 1) && id == FXOS_ID) {
        // FXOS8700CQ: standby, accelerometer only, +/-4g, 100 Hz active.
        if (!sensor_write_reg(FXOS_ADDR, 0x2A, 0x00)
         || !sensor_write_reg(FXOS_ADDR, 0x09, 0x00) // FIFO bypass.
         || !sensor_write_reg(FXOS_ADDR, 0x5B, 0x00)
         || !sensor_write_reg(FXOS_ADDR, 0x0E, 0x01)
         || !sensor_write_reg(FXOS_ADDR, 0x2A, 0x19)) return 0;
    } else return 0;

    delay_us(12000);
    sensor_id = id;
    return id;
}

static int sensor_axis_mg(const uint8_t *p)
{
    if (sensor_id == LSM_ID) {
        // Little-endian, 10 left-aligned bits, 8 mg/count.
        return (int16_t)(p[0] | (p[1] << 8)) / 8;
    }
    // Big-endian, 14 left-aligned bits, 2048 counts/g.
    return (int16_t)((p[0] << 8) | p[1]) * 1000 / 8192;
}

static int sensor_read(int *x, int *y, int *z)
{
    uint8_t data[6];
    if (sensor_id == LSM_ID) {
        if (!sensor_read_regs(LSM_ADDR, 0x28 | 0x80, data, 6)) return 0;
    } else if (sensor_id == FXOS_ID) {
        if (!sensor_read_regs(FXOS_ADDR, 0x01, data, 6)) return 0;
    } else return 0;
    *x = sensor_axis_mg(data);
    *y = sensor_axis_mg(data + 2);
    *z = sensor_axis_mg(data + 4);
    return 1;
}

#endif
