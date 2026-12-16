"""Timed sensor challenges. All timestamps are monotonic seconds."""

import random
import re
from math import ceil, hypot

from play_requests import request_key


def shake_request(text):
    return bool(re.fullmatch(r"(?:振って止める|ふりふり|フリフリ|ぴったり振る)ゲーム"
                             r"(?:を?(?:開始|始めて|やろう))?", request_key(text)))


class ShakeGame:
    title = "ふりふりゲーム"
    intro = "画面に出た数だけ振って止めよう！"
    success = "ぴったり止めたのだ！"
    reactions = (1, 2, 3, 6, 7)  # SHAKE1-3, DIZZY and ANGRY

    def __init__(self, now):
        self.deadline = now + 25
        self.target = random.randint(2, 4)
        self.count = 0
        self.counter = self.last = self.rest = None
        self.failed = ""

    @property
    def hint(self):
        action = "そのまま止めて！" if self.count == self.target else f"あと{self.target - self.count}回！"
        return f"お題は{self.target}回。今{self.count}回。{action}"

    def sample(self, now, frame):
        if self.failed or (self.last is not None and now <= self.last):
            return False
        if self.last is not None and now - self.last > .4:
            self.rest = None
        self.last = now
        if self.counter is not None:
            self.count += (frame.shakes - self.counter) & 255
        self.counter = frame.shakes
        if self.count > self.target:
            self.failed = f"振りすぎなのだ！ お題は{self.target}回だったよ。"
        if self.count != self.target or not 875 <= hypot(frame.x, frame.y, frame.z) <= 1125:
            self.rest = None
        elif self.rest is None:
            self.rest = now
        elif now - self.rest >= 1 and not frame.playing:
            return True
        return False


def snow_request(text):
    return bool(re.fullmatch(r"(?:雪玉|ゆきだま)(?:迷路|ゲーム)(?:を?(?:開始|始めて|やろう))?",
                             request_key(text)))


class SnowMaze:
    title = "雪玉迷路"
    intro = "本体を傾けて●を動かそう。■は壁。★に着いたら本体を水平に！"
    success = "雪玉を星まで運んだのだ！"
    walls = {(1, 0), (1, 1), (3, 1), (3, 2), (0, 3), (1, 3), (3, 3), (4, 3)}

    def __init__(self, now):
        self.deadline = now + 50
        self.last = now
        self.x = self.y = .5
        self.vx = self.vy = self.still = 0

    @property
    def hint(self):
        def symbol(x, y):
            if (x, y) == (int(self.x), int(self.y)):
                return "●"
            if (x, y) == (4, 4):
                return "★"
            return "■" if (x, y) in self.walls else "・"

        rows = ["".join(symbol(i, j) for i in range(5)) for j in range(5)]
        return "\n".join(rows) + ("　星の上で水平に！" if self.x >= 4 and self.y >= 4 else "")

    def clear(self, x, y):
        return 0 <= x < 5 and 0 <= y < 5 and (int(x), int(y)) not in self.walls

    def sample(self, now, frame):
        dt = now - self.last
        if dt <= 0:
            return self.still >= .45
        self.last = now
        if dt > .35 or not 780 <= hypot(frame.x, frame.y, frame.z) <= 1220:
            self.vx = self.vy = self.still = 0
            return False
        # Linear drag limits terminal speed. Small steps and independent
        # axis collision checks allow sliding without tunnelling through walls.
        steps = ceil(dt / .02)
        h = dt / steps
        ax = frame.x * .020 if abs(frame.x) > 75 else 0
        ay = frame.y * .020 if abs(frame.y) > 75 else 0
        for _ in range(steps):
            self.vx = (self.vx + ax * h) / (1 + 4 * h)
            self.vy = (self.vy + ay * h) / (1 + 4 * h)
            if self.clear(self.x + self.vx * h, self.y):
                self.x += self.vx * h
            else:
                self.vx = 0
            if self.clear(self.x, self.y + self.vy * h):
                self.y += self.vy * h
            else:
                self.vy = 0
        if self.x >= 4 and self.y >= 4 and not ax and not ay and hypot(self.vx, self.vy) < .3:
            self.still += dt
        else:
            self.still = 0
        return self.still >= .45


def signal_request(text):
    return bool(re.fullmatch(r"(?:光の合図|光のリズム|合図)ゲーム(?:を?(?:始めて|やろう|開始))?", request_key(text)))


class SignalGame:
    title = "光の合図ゲーム"
    intro = "LEDを明るい方に向けて、短く・長くの順番をまねしてね。"
    success = "光の合図が届いたのだ！"

    def __init__(self, now):
        self.deadline = now + 32
        self.pattern = random.sample(["短", "長", random.choice(("短", "長"))], 3)
        self.step = 0
        self.failed = ""
        self.last = self.bright = self.covered = None
        self.note = ""

    @property
    def hint(self):
        if not self.bright:
            return "LEDを上にして明るい場所で準備してね。"
        code = " ".join(("✓" if i < self.step else "") + mark for i, mark in enumerate(self.pattern))
        return f"{code}　短は約0.6秒、長は約2秒。{self.note}"

    def sample(self, now, frame):
        if self.failed or self.step == len(self.pattern):
            return not self.failed
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .6:
                self.bright = self.covered = None
                self.note = "合図を再開してね。"
        self.last = now
        if not self.bright:
            if frame.light >= 65:
                self.bright = frame.light
            return False
        if self.covered is None:
            if frame.light <= self.bright * .35:
                self.covered = now
                self.note = "手を離すと判定するよ。"
            return False
        if frame.light < self.bright * .72:
            return False
        duration, self.covered = now - self.covered, None
        mark = "短" if .33 <= duration <= 1.05 else "長" if duration >= 1.45 else None
        if not mark:
            self.note = "長さを変えて、同じ合図をもう一度！"
        elif mark != self.pattern[self.step]:
            self.failed = f"{self.step + 1}番目は「{self.pattern[self.step]}」だよ。もう一度挑戦してね！"
        else:
            self.step += 1
            self.note = "正解！"
        return self.step == len(self.pattern)
