"""Short challenges driven by USB sensor samples."""

from math import hypot
import re

from carols import BELLS, SPARK
from play_requests import request_key


def tilt_request(text):
    return bool(re.fullmatch(r"(?:傾けて選曲|傾きで選曲|選曲ゲーム)(?:して|を始めて|開始)?", request_key(text)))


class TiltSelector:
    title = "選曲ゲーム"
    intro = "水平にしてから左右に傾けよう。水平に戻すと決定！"

    def __init__(self, now):
        self.deadline = now + 30
        self.last = self.since = self.pose = None
        self.armed = self.done = False
        self.choice = None

    @property
    def hint(self):
        if not self.armed:
            return "まず水平で止めよう。"
        if self.choice:
            return f"『{self.choice.title}』　水平に戻すと確定、反対側に傾けると変更。"
        return f"左は『{BELLS.title}』、右は『{SPARK.title}』。傾けたまま少し待ってね。"

    @property
    def success(self):
        return f"『{self.choice.title}』に決めたのだ！"

    def sample(self, now, f):
        if self.done:
            return True
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .35:
                self.pose = self.choice = None
                self.armed = False
        self.last = now
        pose = None
        if 850 <= hypot(f.x, f.y, f.z) <= 1150:
            if hypot(f.x, f.y) <= 200:
                pose = "level"
            elif abs(f.x) >= 520 and abs(f.y) < 340:
                pose = BELLS if f.x < 0 else SPARK
        if pose != self.pose:
            self.pose, self.since = pose, now
        elif pose and now - self.since >= .45:
            if pose == "level":
                self.armed = True
                self.done = self.choice is not None
            elif self.armed:
                self.choice = pose
        return self.done
