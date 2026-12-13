// Link to the PC over the board's own DAPLink USB serial port, 115200 8N1.
// Quiet on startup. Only send microphone frames during a renewable 3s lease.
static uint32_t lease, receiving_since;
static int linked, thinking, receiving;
static uint8_t rx[4] __attribute__((aligned(4)));
static uint8_t tx[256] __attribute__((aligned(4)));
static int tx_busy;
static int x, y, z, level, threshold, mood, shakes, listening;

static void receive(uint8_t *dst, unsigned count)
{
    UART(0x534) = (uintptr_t)dst;
    UART(0x538) = count;
    UART(0x110) = 0;
    UART(0x000) = 1;
}

static void serial_init(void)
{
    P0(0x508) = BIT(6);
    P0(0x700 + 6 * 4) = 3;
    P1(0x700 + 8 * 4) = 12;
    UART(0x50C) = 6;
    UART(0x514) = 32 + 8;
    UART(0x524) = 0x01D7E000;
    UART(0x500) = 8; // UARTE with EasyDMA
    receive(rx, 1);
}

static int tx_ready(void)
{
    return !tx_busy || UART(0x120);
}

static void transmit(uint8_t *src, unsigned n)
{
    UART(0x544) = (uintptr_t)src;
    UART(0x548) = n;
    UART(0x120) = 0;
    tx_busy = 1;
    __asm volatile ("dmb" ::: "memory");
    UART(0x008) = 1;
}

// The report and handshake have a dedicated buffer so streaming can stop
// after the last frame without corrupting a transfer already in progress.
static unsigned used;
static void append(const char *s)
{
    while (*s && used < sizeof(tx)) tx[used++] = *s++;
}
static void number(int n)
{
    if (n < 0) { append("-"); n = -n; }
    if (n > 9) number(n / 10);
    if (used < sizeof(tx)) tx[used++] = '0' + n % 10;
}
static void send_text(const char *s)
{
    append(s);
    uint32_t t = micros();
    while (!tx_ready() && micros() - t < 18000) service_audio();
    if (tx_ready()) transmit(tx, used);
    used = 0;
}

static void report(void)
{
    append("SANTAMON4 tune=1 score="); number(tune.count > 0 && !tune_phase);
    append(" auto_mute=1 id="); number(sensor_id);
    append(" mg="); number(x); append(","); number(y); append(","); number(z);
    append(" clip="); number(playing);
    append(" pcm="); number(position);
    append(" done="); number(finished);
    append(" mood="); number(mood);
    append(" mic="); number(mic_enabled);
    append(" bias="); number(mic_bias);
    append(" lvl="); number(level); append("/"); number(threshold);
    append(" sat="); number(mic_clips);
    append(" probe="); number(probe_level);
    append(" touch="); number(touched); append(","); number(touch_us); append("/"); number(touch_base);
    append(" light="); number(light);
    append(" temp="); number(temp_c);
    append(" mag="); number(mag_x); append(","); number(mag_y); append(","); number(mag_z);
    send_text("\r\n");
}

static void tune_report(void)
{
    append("MELODY phase="); number(tune_phase);
    append(" test="); number(tune_test_result);
    append(" max_us="); number(tune_peak_us);
    append(" render_us="); number(tune_render_us);
    append(" hash="); number(tune_crc & 0x7fffffffu);
    append(" shift="); number(tune.shift);
    append(" notes=");
    for (int i = 0; i < tune.count; ++i) {
        if (i) append(",");
        number(tune.notes[i].key);
    }
    send_text("\r\n");
}

// A logarithmic 8-bit representation preserves quiet syllables.
static uint8_t compress_sample(int sample)
{
    int sign = sample < 0 ? 128 : 0;
    unsigned v = (sample < 0 ? -sample : sample) + 132;
    if (v > 32767) v = 32767;
    unsigned e = 24 - __builtin_clz(v);
    return (uint8_t)~(sign | (e << 4) | ((v >> (e+3)) & 15));
}

struct frame {
    uint8_t magic[4];
    uint16_t sequence;
    uint8_t flags, clip, light;
    int8_t temp;
    uint8_t mood, shakes;
    int16_t axes[6];
    uint16_t level, done, threshold, checksum;
    uint8_t audio[160];
};
_Static_assert(sizeof(struct frame)==192, "wire protocol");
static void stream_frame(int16_t *pcm)
{
    static struct frame f __attribute__((aligned(4)));
    static uint16_t seq;
    ++seq;
    if (!linked || receiving || !tx_ready()) return;
    f.magic[0] = 'Z'; f.magic[1] = 'D'; f.magic[2] = '2'; f.magic[3] = '~';
    f.sequence = seq;
    f.flags = !!mic_enabled | (touched << 1) | ((playing != IDLE) << 2) |
              (thinking << 3) | (listening << 4) | (!!mag_ok << 5) | (!!sensor_id << 6) |
              (auto_playing << 7);
    f.clip = playing; f.light = light; f.temp = temp_c;
    f.mood = mood; f.shakes = shakes;
    f.axes[0] = x; f.axes[1] = y; f.axes[2] = z;
    f.axes[3] = mag_x; f.axes[4] = mag_y; f.axes[5] = mag_z;
    f.level = tune_phase ? 0 : auto_playing ? probe_level : level;
    f.done = finished; f.threshold = threshold;
    if (tune_phase) tune_packet(f.audio, milliseconds-started);
    else for (int i = 0; i < 160; ++i)
        f.audio[i] = pcm && playing == IDLE && !thinking ? compress_sample(pcm[i]) : 255;
    f.checksum = 0;
    for (unsigned i = 0; i < sizeof(f); ++i) {
        if (i != 30 && i != 31) f.checksum += ((uint8_t *)&f)[i];
    }
    transmit((uint8_t *)&f, sizeof(f));
}

// V: host sends a 4-byte header then acknowledged 1024-byte PCM blocks.
// Start before the whole utterance has arrived and never write to flash.
static int serial_command(uint32_t now)
{
    if (linked && now - lease > 3000 && !receiving) {
        stop_auto();
        linked = thinking = 0;
    }
    if (receiving && now - receiving_since > 900) {
        UART(0x144) = 0;
        UART(0x004) = 1;
        uint32_t t = micros();
        while (!UART(0x144) && micros() - t < 1000) {}
        if (playing == LIVE) PWM(0x004) = 1;
        receiving = thinking = linked = 0;
        receive(rx, 1);
        send_text("!\n");
        return 0;
    }
    if (!UART(0x110)) return 0;
    __asm volatile ("dmb" ::: "memory");
    if (receiving) {
        lease = receiving_since = now;
        if (receiving == 1) {
            if (rx[0] != 'Z' || rx[1] != 'V' || rx[2] == 0 ||
                rx[2] > 96 || rx[2] + rx[3] != 255) {
                receiving = thinking = 0;
                receive(rx, 1);
                send_text("!\n");
                return 0;
            }
            live_length = (unsigned)rx[2] * 1024;
            live_received = 0;
            receiving = 2;
        } else {
            live_received += 1024;
            if (playing == IDLE && (live_received >= 8192 || live_received == live_length)) {
                thinking = 0;
                play(LIVE);
            }
        }
        if (live_received == live_length) {
            receiving = 0;
            receive(rx, 1);
        } else receive(live_audio + live_received, 1024);
        send_text(">");
        return 0;
    }
    int cmd = rx[0];
    if (cmd == 'V' && linked && playing == IDLE && !tune_phase && !arm_tune) {
        receiving = 1;
        receiving_since = now;
        receive(rx, 4);
        send_text("\nVOICE\n");
        return 0;
    }
    receive(rx, 1);
    if (cmd == '+') { hosted = linked = 1; lease = now; }
    if (cmd == '-') { stop_auto(); linked = thinking = 0; }
    if (cmd == 'X') stop_auto();
    if (cmd == 'T' && linked && !tune_phase && !arm_tune) { stop_auto(); thinking = 1; }
    if (cmd >= 128 && linked) {
        unsigned clip = cmd - 128;
        if (clip == B || clip == SPARK || (clip >= FIRST_QUIP && clip < LIVE))
            auto_request = clip;
    }
    if (cmd == 'R') thinking = 0;
    if (cmd == '?' && tx_ready()) report();
    if (cmd == 'i' && tx_ready()) tune_report();
    return cmd;
}
