"""micro:bit V2 のセンサー、マイク、スピーカー用の USB 通信。"""

from dataclasses import dataclass
import io
import math
import os
import struct
import time

import serial
from serial.tools.list_ports import comports
from banter import LINES

HEADER = struct.Struct("<4sHBBBbBB6h4H")
MAGIC = b"ZD2~"
SIZE = HEADER.size + 160
REPORT_LIMIT = 256  # link.h tx buffer, including line ending
MODELS = (b"SANTAMON4", b"SANTAMON3", b"ZUNDA2")
VOICE_BLOCKS = 96
RAMP_SAMPLES = 128
NAMES = ["クリスマスの挨拶", "プレゼントが落ちそう", "雪がキラキラ", "空飛ぶそり",
         "星のベルのプレゼント", "ジングルベル", "目が回るのだ", "振りすぎなのだ",
         "なでなで", "仲直り", "呼んだのだ？", "うんうん、それで？", "おやすみ",
         "磁石の魔法", "スパークガレージの星"]
FIRST_QUIP = len(NAMES)
NAMES += ["ひとりごと"] * len(LINES) + ["おしゃべり", ""]
MOODS = ["ごきげん", "びっくり", "目が回る", "おこっている", "うとうと"]


def parse_report(line, identities=MODELS):
    """Parse one complete firmware line without resolving conflicting fields by order."""
    if not line.endswith(b"\n") or len(line) > REPORT_LIMIT:
        return None
    body = line[:-1].removesuffix(b"\r")
    if any(n != 9 and not 32 <= n <= 126 for n in body):
        return None
    fields = body.split()
    if len(fields) < 2 or fields[0] not in identities:
        return None
    data = {}
    for field in fields[1:]:
        key, sep, value = field.decode("ascii").partition("=")
        empty_notes = fields[0] == b"MELODY" and key == "notes"
        if (not sep or not key.isidentifier() or key in data or "=" in value
                or (not value and not empty_notes)):
            return None
        data[key] = value
    return fields[0], data


def parse_tune(data):
    if len(data) != 160 or not data.startswith(b"TUN5"):
        return None
    phase, frame, count, shift, hz, us = struct.unpack_from("<BBBbHH", data, 4)
    if phase not in (1, 2, 3) or frame > 250 or count > 36 or (phase == 2 and not count):
        return None
    notes = list(struct.iter_unpack("BBB", data[16:16+3*count]))
    end = 0
    for start, duration, key in notes:
        if start < end or not duration or start+duration > 250 or not 40 <= key <= 84:
            return None
        end = start+duration
    return dict(phase=phase, frame=frame, notes=notes, shift=shift, hz=hz, us=us,
                diagnostic=bool(data[12]))


@dataclass
class Frame:
    seq: int
    flags: int
    clip: int
    light: int
    temp: int
    mood: int
    shakes: int
    x: int
    y: int
    z: int
    mx: int
    my: int
    mz: int
    level: int
    done: int
    threshold: int
    audio: bytes
    mimic: bool = False
    has_score: bool = False
    tune: dict | None = None

    @property
    def mic(self):
        return bool(self.flags & 1)

    @property
    def playing(self):
        return bool(self.flags & 4)

    @property
    def automatic(self):
        return bool(self.flags & 128)

    @property
    def mag(self):
        return round(math.hypot(self.mx, self.my, self.mz))

    def context(self):
        mag = f"磁場は{self.mag}マイクロテスラ。" if self.flags & 32 else ""
        return (f"機嫌は{MOODS[self.mood]}。チップ温度は{self.temp}度。"
                f"明るさは{self.light}/255。{mag}振られた回数は{self.shakes}回。")

    def panel(self, port):
        return dict(port=port, mic=self.mic, level=self.level, threshold=self.threshold,
                    temp=self.temp, light=self.light, mag=self.mag if self.flags & 32 else None,
                    mood=MOODS[self.mood],
                    clip=NAMES[self.clip] if not self.tune else "鼻歌まねっこ", shakes=self.shakes,
                    mimic=self.mimic, has_score=self.has_score, tune=self.tune)


def convert_voice(wav):
    """Prepare onboard playback. An empty result routes the original WAV to the PC."""
    import numpy as np
    from scipy.io import wavfile

    rate, data = wavfile.read(io.BytesIO(wav))
    if rate != 24000 or data.ndim != 1:
        raise ValueError("24kHz mono WAV が必要です")
    if data.dtype.kind != "i" or data.dtype.itemsize != 2:
        raise ValueError("16ビット符号付きPCMのWAVが必要です")
    if not data.size:
        raise ValueError("WAVに音声データがありません")
    capacity = (VOICE_BLOCKS * 1024 - 2 * RAMP_SAMPLES) * 384 // 125
    if data.size > capacity:
        # Only remove excess digital silence, never a quiet consonant or a pause.
        # Preserve VOICEVOX's 50 ms pre-roll and 100 ms post-roll if present.
        leading = int(np.argmax(data != 0))
        if data[leading] == 0:
            return b""
        trailing = int(np.argmax(data[::-1] != 0))
        excess = data.size - capacity
        left = min(excess, max(0, leading - 1200))
        if excess - left > max(0, trailing - 2400):
            return b""
        data = data[left:left+capacity]
    from scipy import signal
    x = signal.resample_poly(data.astype(float) / 32768, 125, 384)
    x = signal.sosfilt(signal.butter(2, 235, "high", fs=7812.5, output="sos"), x)
    power = signal.fftconvolve(x*x, np.ones(512)/512, mode="same")
    x = 0.93 * np.tanh(0.42 * x / np.sqrt(np.maximum(0.035**2, power)))
    # Join the PWM ramps at the zero signal, even when the WAV cuts through a syllable.
    # At the board's sample rate, 32 samples take just over 4 ms.
    fade = np.linspace(0, 1, min(32, (x.size + 1) // 2))
    x[:fade.size] *= fade
    x[-fade.size:] *= fade[::-1]
    ramp = np.arange(RAMP_SAMPLES, dtype=np.uint8)
    audio = np.r_[ramp, np.rint(128 + x*127).astype(np.uint8), ramp[::-1]].tobytes()
    return audio.ljust((len(audio)+1023)//1024*1024, b"\x00")


def microbit_devices():
    """Enumerate V2 port names and DAPLink serials without opening any device."""
    return [(p.device, p.serial_number) for p in comports() if (p.vid, p.pid) == (0x0D28, 0x0204)
            and (p.serial_number or "").startswith(("9903", "9904", "9905", "9906"))]


def microbit_ports():
    return [port for port, _ in microbit_devices()]


def selected_port():
    """Select only an enumerated V2. If both filters are present they must agree."""
    requested = os.environ.get("SANTA_PORT", "").strip()
    serial_id = os.environ.get("SANTA_SERIAL", "").strip()
    if serial_id:
        matches = [port for port, number in microbit_devices() if number.casefold() == serial_id.casefold()]
        if len(matches) != 1:
            raise OSError("SANTA_SERIAL に一致する基板を1台にしてください。usb_probe.py --list で確認できます。")
        if requested and requested.casefold() != matches[0].casefold():
            raise OSError("SANTA_PORT と SANTA_SERIAL が異なる基板を指しています。差し替え時は SANTA_PORT を解除してください。")
        return matches[0]
    found = microbit_ports()
    if not found:
        raise OSError("micro:bit V2 の候補は0台です。データ通信対応のUSBでつないでください。")
    if requested:
        matches = [port for port in found if requested.casefold() == port.casefold()]
        if len(matches) == 1:
            return matches[0]
        raise OSError(f"SANTA_PORT に指定したポートを確認してください。接続候補は {', '.join(found)} です。")
    if len(found) != 1:
        raise OSError(f"micro:bit V2 の候補は{len(found)}台です。1台にするか、"
                      f"SANTA_PORT に使用するポートを指定してください（{', '.join(found)}）。")
    return found[0]


class Board:
    damaged_frames = 0

    def __init__(self, port=None):
        if port is None:
            port = selected_port()
        self.port = port
        self.io = serial.Serial(port, 115200, timeout=.035, write_timeout=1)
        self.buffer = bytearray()
        self.last_lease = float("-inf")
        try:
            time.sleep(.1)
            self.io.reset_input_buffer()
            self._write(b"-", "通信のリセット")
            time.sleep(.08)
            model, capabilities = self._identify()
            self.chatter = model == b"SANTAMON4"
            self.auto_muted = self.chatter and capabilities.get("auto_mute") == "1"
            self.mimic = self.chatter and capabilities.get("tune") == "1"
            self.has_score = self.mimic and capabilities.get("score") == "1"
            self.songs = model != b"ZUNDA2"
            self.io.timeout = .035
            self.heartbeat()
        except Exception:
            self.io.close()
            raise

    def _identify(self):
        # Bound both total read time and bytes if a different image streams binary data.
        self.io.timeout = .4
        for _ in range(2):
            self.io.reset_input_buffer()
            self._write(b"?", "機種情報の要求")
            line = self.io.read_until(b"\n", size=REPORT_LIMIT)
            report = parse_report(line)
            if report is not None:
                return report
        raise OSError("機種情報を取得できません。USB接続とサンタもんのHEXを確認してください")

    def _write(self, data, stage):
        # A cancelled serial write may return a short count instead of raising.
        try:
            sent = self.io.write(data)
        except OSError as exc:
            raise OSError(f"{stage}の書き込みに失敗しました。{exc}") from exc
        if sent != len(data):
            raise OSError(f"{stage}の書き込みが途中で止まりました（{sent}/{len(data)}バイト）")

    def heartbeat(self):
        elapsed = time.monotonic() - self.last_lease
        if elapsed >= .8:
            # link.h drops the stream after 3 s. On wake, discard pre-sleep frames
            # from both queues before asking for current microphone/sensor data.
            if elapsed > 3 and math.isfinite(self.last_lease):
                self.buffer.clear()
                self.io.reset_input_buffer()
            self._write(b"+", "通信の開始・更新")
            self.last_lease = time.monotonic()

    def read(self):
        self.heartbeat()
        b = self.buffer
        if len(b) < SIZE:
            b.extend(self.io.read(max(SIZE-len(b), min(4096, self.io.in_waiting))))
        # A failed checksum need not cost another event loop iteration. Search
        # only the bytes we already have and keep partial frames for next time.
        pos = 0
        while True:
            pos = b.find(MAGIC, pos)
            if pos == -1:
                del b[:-(len(MAGIC)-1)]
                return
            if len(b) - pos < SIZE:
                del b[:pos]
                return
            fields = HEADER.unpack_from(b, pos)
            if (fields[3] < len(NAMES) and fields[6] < len(MOODS)
                    and sum(b[pos:pos+30]) + sum(b[pos+32:pos+SIZE]) == fields[-1]):
                break
            self.damaged_frames += 1
            pos += len(MAGIC)
        del b[:pos]
        result = Frame(*fields[1:-1], bytes(b[32:SIZE]))
        if getattr(self, "mimic", False):
            result.mimic = True
            if result.audio.startswith(b"TUN5"):
                result.tune = parse_tune(result.audio)
                result.audio = bytes([255])*160
                if result.tune:
                    self.has_score = result.tune["phase"] == 2
            result.has_score = self.has_score
        del b[:SIZE]
        if not getattr(self, "chatter", False):
            # Old images put LIVE and IDLE immediately after the built-in clips.
            # Also accept the current IDLE sentinel on a non-playing frame.
            live = FIRST_QUIP if self.songs else FIRST_QUIP - 1
            if result.clip in (live, live + 1):
                result.clip += len(NAMES) - 2 - live
            elif result.clip > live + 1 and (result.playing or result.clip != len(NAMES) - 1):
                return None
        return result

    def replay_score(self):
        if not self.mimic or not self.has_score:
            raise ValueError("本体に再演できる鼻歌がありません。")
        self._write(b"P", "鼻歌の再演")

    def start_auto(self, clip):
        if not self.chatter or not (clip in (5, 14) or FIRST_QUIP <= clip < FIRST_QUIP + len(LINES)):
            raise ValueError("自動再生できない音声です")
        self._write(bytes([128 + clip]), "自動再生の要求")

    def _expect_ack(self, stage):
        try:
            reply = self.io.read(1)
        except OSError as exc:
            raise OSError(f"{stage}の応答を読み取れません。{exc}") from exc
        if reply == b">":
            return
        if not reply:
            raise OSError(f"{stage}の応答待ちがタイムアウトしました")
        if reply == b"!":
            raise OSError(f"{stage}の受信を本体が中断しました（!）")
        raise OSError(f"{stage}に予期しない応答がありました（0x{reply.hex()}）")

    def send_voice(self, data, stopping=lambda: False):
        """Stream unsigned 7812.5 Hz PCM. Return after the final block is queued."""
        blocks = len(data) // 1024
        if not 1 <= blocks <= VOICE_BLOCKS or len(data) % 1024:
            raise ValueError("音声の長さが本体の上限を超えました")
        if stopping():
            raise InterruptedError()
        self.buffer.clear()
        self.io.reset_input_buffer()
        self._write(b"V", "音声転送の要求")
        timeout = self.io.timeout
        self.io.timeout = .45
        try:
            if not self.io.read_until(b"\nVOICE\n", size=1024).endswith(b"\nVOICE\n"):
                raise OSError("本体が応答しません")
            if stopping():
                raise InterruptedError()
            self._write(b"ZV" + bytes((blocks, 255-blocks)), "音声ヘッダー")
            self._expect_ack("音声ヘッダー")
            for offset in range(0, len(data), 1024):
                if stopping():
                    raise InterruptedError()
                stage = f"音声ブロック {offset//1024 + 1}"
                self._write(data[offset:offset+1024], stage)
                self._expect_ack(stage)
            self.last_lease = time.monotonic()
        finally:
            self.io.timeout = timeout

    def close(self):
        try:
            self.io.write(b"-")
        except OSError:
            pass
        self.io.close()
