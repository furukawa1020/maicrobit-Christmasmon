"""Time-based games for the USB sensor stream."""
from math import hypot

from play_requests import request_key


def matches(factory):
    return lambda text: request_key(text) in (factory.title, factory.title + "を始めて")


class Round:
    duration = 35
    failed = ""

    def __init__(self, now):
        self.last = None
        self.deadline = now + self.duration
        self.hint = self.intro
        self.done = False
        self.reset()

    def sample(self, now, frame):
        if self.done or self.failed:
            return self.done
        dt = 0 if self.last is None else now - self.last
        if self.last is not None and dt <= 0:
            return False
        self.last = now
        if dt > .35:
            self.reset()
            self.hint = "測定が途切れたよ。もう一度！"
        else:
            self.done = bool(self.step(now, dt, frame))
        return self.done


class Curling(Round):
    title = "カーリングゲーム"
    intro = "右に傾けて投げ、水平に戻そう。目標は100！"
    success = "ぴったり止まったよ！"

    def reset(self):
        self.speed = self.distance = 0.
        self.sliding = False

    def step(self, now, dt, f):
        if not 800 <= hypot(f.x, f.y, f.z) <= 1200:
            self.reset()
            self.hint = "振らずに右へ傾けよう。"
            return
        v = self.speed
        if not self.sliding and f.x > 120:
            self.speed = min(150., v + dt * min(f.x, 600) / 6)
        elif v > 0:
            self.sliding = True
            dt = min(dt, v / 100)
            self.speed = max(0., v - 100 * dt)
        self.distance += (v + self.speed) * dt / 2
        if self.distance > 115:
            self.failed = "行きすぎ！ 次は早めに水平に戻そう。"
        elif self.sliding and self.speed < .01:
            if self.distance >= 85:
                self.success = f"目標まで{abs(100-self.distance):.1f}！"
                return True
            self.failed = f"あと{100-self.distance:.1f}！ もう少し長く傾けよう。"
        estimate = self.distance + self.speed**2 / 200
        self.hint = f"現在 {self.distance:.0f}　止まる予測 {estimate:.0f}　目標 85〜115"



GAMES = {
    "curling": (Curling, matches(Curling)),
}
