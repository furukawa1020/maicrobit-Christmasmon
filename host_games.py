"""Christmas activities using the direction of gravity and light."""
from math import atan2, degrees, hypot, remainder, tau
import re

from play_requests import request_key


def wreath_request(text):
    return bool(re.fullmatch(r"(?:クリスマス)?(?:リース|りーす)ゲーム(?:を?(?:始めて|やろう|開始))?",
                             request_key(text)))


def composer_request(text):
    return bool(re.fullmatch(r"(?:ベル作曲|ベルで作曲|ベル作曲ゲーム)(?:を?(?:しよう|始めて|やろう|開始))?",
                             request_key(text)))


class BellComposer:
    title = "ベル作曲"
    intro = "水平から ←ド ↑ミ →ソ ↓ラ の順番を自由に選ぼう！"
    keys = {"←": ("ド", 72), "↑": ("ミ", 76), "→": ("ソ", 79), "↓": ("ラ", 81)}

    def __init__(self, now):
        from stage_games import Hold
        self.deadline = now + 45
        self.hold = Hold()
        self.ready = False
        self.picks = []
        self.hint = self.intro

    @property
    def melody(self):
        return tuple(self.keys[d][1] for d in self.picks)

    @property
    def success(self):
        return "ベル完成！ " + "・".join(self.keys[d][0] for d in self.picks)

    def sample(self, now, f):
        from stage_games import pose
        if len(self.picks) == 4:
            return True
        if self.hold.last is not None and now - self.hold.last > .35:
            self.ready = False
        direction = pose(f)
        if self.hold.stable(now, direction, .25):
            if direction == "水平":
                self.ready = True
            elif self.ready and direction in self.keys:
                self.picks.append(direction)
                self.ready = False
        heard = "・".join(self.keys[d][0] for d in self.picks)
        action = "←ド ↑ミ →ソ ↓ラ" if self.ready else "いったん水平に戻そう"
        self.hint = f"{len(self.picks)} / 4　{heard}　{action}"
        return len(self.picks) == 4

class Wreath:
    title = "リースゲーム"
    intro = "本体を傾け、低い側がぐるっと一周するように動かそう！"
    success = "一周できたよ！ クリスマスリースの完成なのだ！"

    def __init__(self, now):
        self.deadline = now + 32
        self.last = self.angle = None
        self.total = 0
        self.hint = self.intro
        self.done = False

    def sample(self, now, f):
        if self.done:
            return True
        if self.last is not None and now <= self.last:
            return False
        gap = self.last is not None and now - self.last > .35
        self.last = now
        if not 820 <= hypot(f.x, f.y, f.z) <= 1180 or hypot(f.x, f.y) < 350:
            self.angle = None
            self.total = 0
            self.hint = "水平からもう少し傾け、ゆっくり回してね。"
            return False
        angle = atan2(f.y, f.x)
        # Signed shortest angular distance, including the crossing at +/- pi.
        step = 0 if self.angle is None else remainder(angle - self.angle, tau)
        self.angle = angle
        if gap or abs(step) > 1.05:
            self.total = 0
            self.hint = "つながらなかったよ。ここから一周しよう！"
            return False
        self.total += step
        self.done = abs(self.total) >= tau - 1e-6
        turn = min(360, round(degrees(abs(self.total))))
        self.hint = f"輪の完成まで　あと{360-turn}度"
        return self.done
