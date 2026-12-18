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
