"""Games that need sustained poses rather than a single accelerometer reading."""
from math import hypot
import random
import re

from play_requests import request_key


def directions_request(text):
    return bool(re.fullmatch(r"(?:方向記憶|矢印|やじるし)ゲーム(?:を?(?:始めて|やろう|開始))?",
                             request_key(text)))


def pose(f):
    if 840 <= hypot(f.x, f.y, f.z) <= 1160:
        if hypot(f.x, f.y) <= 220:
            return "水平"
        if abs(f.x) >= 540 and abs(f.y) < 330:
            return "←" if f.x < 0 else "→"
        if abs(f.y) >= 540 and abs(f.x) < 330:
            return "↑" if f.y < 0 else "↓"


class Hold:
    """Start a new dwell after a gap, a shaky sample or a direction change."""

    def __init__(self):
        self.last = self.since = self.value = None

    def stable(self, now, value, duration=.3):
        if self.last is not None and now <= self.last:
            return False
        if self.last is None or now - self.last > .35 or self.value != value:
            self.since, self.value = now, value
        self.last = now
        return bool(value) and now - self.since >= duration


def delivery_request(text):
    return bool(re.fullmatch(r"(?:プレゼント)?(?:配達|はいたつ)ゲーム(?:を?(?:始めて|やろう|開始))?",
                             request_key(text)))


class Delivery:
    title = "配達ゲーム"
    intro = "明るい場所で水平にしてね。サンタの配達に出発！"
    success = "プレゼントを届けて、そりで帰ってきたのだ！"

    def __init__(self, now):
        self.deadline = now + 35
        self.hold = Hold()
        self.direction = random.choice("←→")
        self.phase = "start"
        self.hint = self.intro
        self.last = None

    def sample(self, now, f):
        if self.phase == "done":
            return True
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .5:
                self.phase = "start"
                self.hint = self.intro
        self.last = now
        direction = pose(f)
        if self.phase == "start":
            if self.hold.stable(now, direction == "水平" and f.light >= 55, .45):
                self.bright = f.light
                self.phase = "tilt"
                self.hint = f"手を離して {self.direction} に傾けよう。"
        elif self.phase == "tilt":
            if self.hold.stable(now, "tilt" if direction == self.direction and
                                f.light >= .55 * self.bright else None):
                self.phase = "cover"
                self.hint = "そのままLEDを手で隠そう！"
        elif self.phase == "cover":
            if direction != self.direction:
                self.phase = "tilt"
                self.hint = f"手を離して、もう一度 {self.direction} に傾けよう。"
                self.hold = Hold()
            elif self.hold.stable(now, "cover" if f.light <= .3 * self.bright else None):
                self.phase = "return"
                self.hint = "届いたよ！ 手を離して水平に戻そう。"
        elif self.hold.stable(now, "return" if direction == "水平" and
                              f.light >= .65 * self.bright else None):
            self.phase = "done"
        return self.phase == "done"

def body_clock_request(text):
    return bool(re.fullmatch(r"(?:[三3]秒|体内時計)ゲーム(?:を?(?:始めて|やろう|開始))?",
                             request_key(text)))


class BodyClock:
    title = "3秒ゲーム"
    intro = "まず水平にしよう。本体を立てて3秒で戻すのだ！"
    hide_remaining_time = True

    def __init__(self, now):
        self.deadline = now + 30
        self.failed = self.success = ""
        self.reset()

    def reset(self):
        self.hold = Hold()
        self.ready = False
        self.started = None
        self.hint = self.intro

    def sample(self, now, f):
        if self.failed or self.success:
            return bool(self.success)
        if self.hold.last is not None and now - self.hold.last > .35:
            self.reset()
            self.hint = "測定が途切れたよ。水平からもう一度！"
        vertical = (abs(f.z) <= 270 and 840 <= hypot(f.x, f.y, f.z) <= 1160)
        value = "縦" if vertical else pose(f)
        if not self.hold.stable(now, value, .22):
            return False
        if not self.ready:
            if value == "水平":
                self.ready = True
                self.hint = "本体を立てた瞬間から数えてね。"
        elif self.started is None:
            if vertical:
                self.started = self.hold.since
                self.hint = "3秒だと思ったら水平に戻そう！"
        elif value == "水平":
            elapsed = self.hold.since - self.started
            error = round(elapsed - 3, 6)
            result = f"記録 {elapsed:.2f}秒　ずれ {error:+.2f}秒。"
            if abs(error) <= .35:
                self.success = result + "体内時計が正確なのだ！"
            else:
                self.failed = result + ("少し早かったね！" if error < 0 else "少し遅かったね！")
        return bool(self.success)

class Directions:
    title = "方向記憶ゲーム"
    intro = "矢印を3つ覚えよう。↑はUSB端子の方だよ。"
    success = "3つとも正解！ ぜんぶ覚えていたのだ！"

    def __init__(self, now):
        self.sequence = random.sample("←→↑↓", 3)
        self.show_until = now + 4
        self.deadline = now + 32
        self.hold = Hold()
        self.step = 0
        self.ready = False
        self.failed = ""
        self.hint = "覚えてね　" + "　".join(self.sequence) + "　↑はUSB側"

    def sample(self, now, f):
        if self.step == len(self.sequence):
            return True
        if self.failed or now < self.show_until:
            return False
        direction = pose(f)
        if self.hold.stable(now, direction):
            if direction == "水平":
                self.ready = True
            elif self.ready:
                if direction != self.sequence[self.step]:
                    self.failed = f"{self.step+1}手目は{self.sequence[self.step]}だったのだ！"
                    return False
                self.ready = False
                self.step += 1
        self.hint = f"{self.step+1}手目をどうぞ！" if self.ready else "一度水平に戻そう。"
        return self.step == len(self.sequence)
