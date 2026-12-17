"""Build a standalone micro:bit V2 HEX. No device access or flashing here."""

import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile
import wave

import numpy as np
from scipy import signal
from scipy.io import wavfile
from banter import LINES
from firmware_check import FLASH_SIZE, check_image


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
RATE = 7812.5  # 16 MHz / 256 PWM steps / 8 periods per sample
SONGS = {"b", "spark"}
CLIPS = ("hello", "shake1", "shake2", "shake3", "a", "b",
         "dizzy", "angry", "pat", "calm", "listen1", "listen2", "sleepy", "magic", "spark",
         *LINES)

# IMA ADPCM step table. Each clip resets its predictor to zero PWM duty.
STEPS = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31,
         34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
         157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544,
         598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878,
         2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894,
         6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289,
         16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767)
INDEX = (-1, -1, -1, -1, 2, 4, 6, 8)


def speaker_duty():
    # Map unsigned PCM to the full 0..256 PWM range on the board.
    # Boost quiet syllables and roll off progressively near the rails.
    gain = 3.25
    x = (np.arange(256) - 128) / 128
    duty = np.rint(128 + 128 * np.tanh(gain * x) / np.tanh(gain)).astype(int)
    assert (duty[0], duty[128], duty[-1]) == (0, 128, 256)
    assert np.all(np.diff(duty) >= 0)
    return duty


def encode(pcm):
    # Match the rounded delta used in santa.c. Low nibble plays first.
    predictor = index = 0
    result = bytearray((len(pcm) + 1) // 2)
    for i, target in enumerate(pcm.tobytes()):
        step = STEPS[index]
        error = (target << 8) - predictor
        code = min(7, abs(error) * 4 // step)
        delta = (2 * code + 1) * step >> 3
        predictor = max(0, min(65535, predictor + (-delta if error < 0 else delta)))
        index = max(0, min(88, index + INDEX[code]))
        result[i//2] |= (code | (8 if error < 0 else 0)) << (4 * (i & 1))
    return result


def clip_path(name):
    directory = ROOT / "voices"
    if name in LINES:
        directory /= "banter"
    return directory / f"{name}.wav"


def packed_size(name):
    """Exact IMA ADPCM payload from a complete WAV, including both 256-sample ramps."""
    path = clip_path(name)
    try:
        with wave.open(str(path), "rb") as source:
            if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (24000, 1, 2):
                raise ValueError(f"{name}.wav は24kHzモノラルの16ビットPCMにしてください。")
            count = source.getnframes()
            # The declared data length can outlive the final frames of a partial copy.
            if count:
                source.setpos(count - 1)
                if len(source.readframes(1)) != 2:
                    raise ValueError(f"{name}.wav の音声データが途中で切れています。")
            samples = (count * 125 + 383) // 384
    except (OSError, EOFError, wave.Error, struct.error, RuntimeError) as exc:
        raise ValueError(f"{name}.wav のヘッダーまたは音声データを読み取れません。") from exc
    if samples < 3:
        raise ValueError(f"{name}.wav は短すぎます。")
    return (samples + 512 + 1) // 2


def check_budget():
    sizes = [(packed_size(name), name) for name in CLIPS]
    total = sum(size for size, _ in sizes)
    print(f"収録音声 {total} / {FLASH_SIZE} バイト。プログラムや楽器データなどの容量も別途必要です。")
    for size, name in sorted(sizes, reverse=True)[:5]:
        print(f"  {name}.wav  {size} バイト")
    if total >= FLASH_SIZE:
        raise ValueError("収録音声だけでフラッシュ容量に達します。長い素材を短くしてください。")
    return total


def make_clip(name):
    rate, data = wavfile.read(clip_path(name))
    if data.ndim != 1 or data.dtype != np.int16 or rate != 24000:
        raise ValueError(f"{name}: expected mono 24 kHz PCM16")
    # At least one sample must remain between the two silent endpoints.
    if data.size * 125 <= 2 * 384:
        raise ValueError(f"{name}.wav は短すぎます。24kHzで7サンプル以上必要です。")
    song = name in SONGS
    x = signal.resample_poly(data.astype(float) / 32768, 125, 384)
    # Keep the consonants clear on the small speaker. Use a soft
    # limiter and gently raise quieter syllables without amplifying silence.
    x = signal.sosfilt(signal.butter(2, 215 if song else 270, "high", fs=RATE, output="sos"), x)
    envelope = np.sqrt(np.maximum(0, signal.fftconvolve(
        x * x, np.ones(1024) / 1024, mode="same")))
    x = np.tanh(x * (0.42 / np.maximum(0.035, envelope))) * 0.93

    fade = np.linspace(0, 1, min(160, x.size // 2))
    x[:fade.size] *= fade
    x[-fade.size:] *= fade[::-1]
    pcm = np.rint(128 + 127 * np.clip(x, -1, 1)).astype(np.uint8)
    # Ramp duty cycle to/from idle to avoid a click when PWM starts/stops.
    ramp = np.arange(128, dtype=np.uint8).repeat(2)
    return np.r_[ramp, pcm, ramp[::-1]]


def pack_clips():
    names = ", ".join(name.upper() for name in CLIPS)
    with (OUT / "voices.h").open("w", encoding="ascii") as f:
        print(f"enum clip_id {{ {names}, LIVE, IDLE }};", file=f)
        print("#define FIRST_QUIP " + next(iter(LINES)).upper(), file=f)
        print("static const int16_t steps[] = {" + ",".join(map(str, STEPS)) + "};", file=f)
        print("static const int8_t changes[] = {" + ",".join(map(str, INDEX)) + "};", file=f)
        print("static const uint16_t speaker_duty[] = {" + ",".join(map(str, speaker_duty())) + "};", file=f)
        for name in CLIPS:
            buf = encode(make_clip(name))
            print(f"{name:8} {2 * len(buf) / RATE:4.2f} s")
            print(f"static const uint8_t pcm_{name}[] = {{", file=f)
            for i in range(0, len(buf), 40):
                print(",".join(map(str, buf[i:i+40])) + ",", file=f)
            print("};", file=f)
        print("static const struct { const uint8_t *data; uint32_t len; } clips[] = {", file=f)
        for name in CLIPS:
            print(f"    {{pcm_{name}, 2 * sizeof(pcm_{name})}},", file=f)
        print("};", file=f)


def zig_command():
    if "ZIG" in os.environ:
        return [os.environ["ZIG"]]
    if shutil.which("zig"):
        return ["zig"]
    if "LOCALAPPDATA" in os.environ:
        local = Path(os.environ["LOCALAPPDATA"]) / "maicrobittest-build/compiler/ziglang/zig.exe"
        if local.is_file():
            return [str(local)]
    return [sys.executable, "-m", "ziglang"]


def hex_line(kind, addr, data):
    body = struct.pack(">BHB", len(data), addr, kind) + data
    return ":" + body.hex().upper() + f"{-sum(body) & 255:02X}\n"


def write_hex(f, binary):
    for offset in range(0, len(binary), 16):
        if offset % 65536 == 0:
            f.write(hex_line(4, 0, struct.pack(">H", offset >> 16)))
        f.write(hex_line(0, offset & 65535, binary[offset:offset+16]))
    # V2 board reset switch on P0.18. Keep the edge pins in GPIO mode.
    f.write(hex_line(4, 0, b"\x10\x00"))
    f.write(hex_line(0, 0x1200, struct.pack("<4I", 18, 18, 0xffffffff, 0xfffffffe)))
    f.write(hex_line(1, 0, b""))


def publish_hex(binary, target):
    """Validate a closed temporary file on the same volume before publishing it."""
    if not 28 <= len(binary) <= FLASH_SIZE:
        raise ValueError("V2のファームウェアのサイズが範囲外です。")
    staging = None
    try:
        with NamedTemporaryFile("w", encoding="ascii", newline="\n", dir=target.parent,
                                prefix=target.name + ".", delete=False) as stream:
            staging = Path(stream.name)
            write_hex(stream, binary)
        if check_image(staging) != len(binary):
            raise ValueError("書き出したHEXのデータ長が一致しません。")
        staging.replace(target)
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)


def build():
    check_budget()
    OUT.mkdir(exist_ok=True)
    pack_clips()
    zig = zig_command()
    subprocess.run(zig + [
        "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4",
        "-std=c11", "-Os", "-Wall", "-Wextra", "-Werror", "-ffreestanding",
        "-fno-stack-protector", "-nostdlib", "-Wl,-T,microbit.ld", "-Ibuild",
        "santa.c", "-o", "build/santa.elf",
    ], cwd=ROOT, check=True)
    subprocess.run(zig + ["objcopy", "-O", "binary", "build/santa.elf", "build/santa.bin"],
                   cwd=ROOT, check=True)
    binary = (OUT / "santa.bin").read_bytes()
    hexfile = ROOT / "zunda-santa-v2.hex"
    publish_hex(binary, hexfile)
    print(f"{hexfile.name}: {len(binary)} / {FLASH_SIZE} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", action="store_true", help="音声容量だけを算出し、ビルドや書き出しはしません。")
    try:
        if parser.parse_args().budget:
            check_budget()
        else:
            build()
    except ValueError as exc:
        sys.exit(str(exc))
