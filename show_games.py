"""Timed sensor challenges. All timestamps are monotonic seconds."""

import random
import re

from play_requests import request_key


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
