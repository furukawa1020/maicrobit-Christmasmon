"""Short challenges driven by USB sensor samples."""

from math import hypot
import re
import random
from statistics import median

from carols import BELLS, SPARK
from play_requests import request_key


def shade_request(text):
    return bool(re.fullmatch(r"(?:影合わせ|かげあわせ|半分の明るさ)ゲーム(?:を?(?:始めて|やろう|開始))?",
                             request_key(text)))


class ShadeGame:
    title = "影合わせゲーム"
    intro = "明るい状態、手で覆った状態を測ってから、半分の明るさを狙ってね。"
    success = "半分の明るさで止められたのだ！"

    def __init__(self, now):
        self.deadline = now + 35
        self.last = None
        self.calibrate()

    def calibrate(self):
        self.high = self.low = self.hold = self.since = None
        self.hint = "LEDを明るい方に向けて手を離してね。"
        self.won = False

    def stable(self, now, value):
        if self.since is None or max(value, self.hi) - min(value, self.lo) > 8:
            self.since = now
            self.lo = self.hi = value
        self.lo, self.hi = min(value, self.lo), max(value, self.hi)
        return now - self.since >= .75

    def sample(self, now, f):
        if self.won:
            return True
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .65:
                self.calibrate()
        self.last = now
        light = f.light
        if self.high is None:
            if light < 50:
                self.since = None
            elif self.stable(now, light):
                self.high = (self.hi + self.lo) / 2
                self.since = None
                self.cover_by = now + 7
                self.hint = "次は手でLEDをしっかり覆ってね。"
            return False
        if self.low is None:
            if now > self.cover_by:
                self.calibrate()
                self.hint = "明暗の差が足りません。明るい方に向けて測り直そう。"
            elif self.high - light < 35:
                self.since = None
            elif self.stable(now, light):
                self.low = (self.hi + self.lo) / 2
                self.hint = "手を少しずつ離して、明るさ50%を狙おう！"
            return False
        level = 100 * (light - self.low) / (self.high - self.low)
        if 40 <= level <= 60:
            if self.hold is None:
                self.hold = now
            self.won = now - self.hold >= 1.0
            guide = "そのまま1秒キープ！"
        else:
            self.hold = None
            guide = "もう少し覆ってね。" if level > 60 else "手を少し離してね。"
        self.hint = f"今 {min(100, max(0, round(level)))}%　{guide}"
        return self.won


def freeze_request(text):
    return bool(re.fullmatch(r"(?:だるまさんがころんだ|だるまさんが転んだ|ストップゲーム)"
                             r"(?:を?(?:しよう|始めて|やろう|開始))?", request_key(text)))


class FreezeGame:
    title = "ストップゲーム"
    intro = "「動いて」でゆっくり傾けて、「止まって」でぴたっと止めよう！"
    success = "二度ともちゃんと止まれたのだ！"

    def __init__(self, now):
        self.deadline = now + 26
        self.last = None
        self.rounds = 0
        self.failed = ""
        self.start_motion(now)

    def start_motion(self, now):
        self.phase = "go"
        self.change = now + random.uniform(2.4, 4.5)
        self.anchor = self.off_since = None
        self.moved = 0

    @property
    def hint(self):
        cue = "動いて！ ゆっくり傾けよう。" if self.phase == "go" else "止まって！"
        return f"{min(self.rounds + 1, 2)}/2　{cue}"

    def sample(self, now, f):
        if self.failed or self.rounds == 2:
            return self.rounds == 2
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .35:
                self.start_motion(now)
        self.last = now
        position = (f.x, f.y, f.z)
        if self.phase == "grace":
            self.settling.append(position)
            if now >= self.change:
                self.anchor = tuple(median(axis) for axis in zip(*self.settling[-3:]))
                self.phase = "stop"
                self.change = now + 1.45
            return False
        if self.anchor is None:
            self.anchor = position
        delta = hypot(*(a - b for a, b in zip(position, self.anchor)))
        if self.phase == "go":
            if delta >= 190 and 800 <= hypot(*position) <= 1200:
                self.moved += 1
                self.anchor = position
            if now >= self.change:
                if self.moved < 3:
                    self.failed = "動きが足りないよ。合図の間は左右に傾けてね！"
                else:
                    self.phase = "grace"
                    self.settling = []
                    self.change = now + .5
        elif delta > 170:
            if self.off_since is None:
                self.off_since = now
            elif now - self.off_since >= .18:
                self.failed = "動いたのを見つけたのだ！"
        else:
            self.off_since = None
            if now >= self.change:
                self.rounds += 1
                self.start_motion(now)
        return self.rounds == 2


def rhythm_request(text):
    return bool(re.fullmatch(r"(?:手拍子|てびょうし|拍手)ゲーム(?:を?(?:始めて|やろう|開始))?", request_key(text)))


class ClapGame:
    title = "手拍子ゲーム"
    intro = "少し静かにしてから、画面の拍に合わせて4回たたいてね！"
    period = .60

    def __init__(self, now):
        self.deadline = now + 23
        self.last = self.beat_start = self.rise = None
        self.noise = []
        self.hits = []
        self.failed = self.success = ""

    @property
    def hint(self):
        if self.beat_start is None:
            return "会場の音を測っています。少し静かにしてね。"
        step = int((self.last - self.beat_start) / self.period) % 4
        marks = "　".join("●" if i == step else "○" for i in range(4))
        return f"{marks}　100 BPM　手拍子 {len(self.hits)}/4"

    def sample(self, now, f):
        if self.success or self.failed:
            return bool(self.success)
        if not f.mic:
            self.failed = "マイクをONにしてから手拍子ゲームを始めてね。"
            return False
        if self.last is not None:
            if now <= self.last:
                return False
            if now - self.last > .2:
                self.noise.clear()
                self.hits.clear()
                self.beat_start = self.rise = None
        self.last = now
        if self.beat_start is None:
            self.noise.append(f.level)
            if len(self.noise) >= 35:
                self.threshold = max(170, median(self.noise) * 2.9)
                self.beat_start = now
            return False
        if self.rise is None:
            if f.level >= self.threshold:
                self.rise = now
            return False
        if f.level > self.threshold * .55:
            return False
        start, self.rise = self.rise, None
        if now - start > .2 or (self.hits and start - self.hits[-1] < .26):
            return False
        if self.hits and start - self.hits[-1] > 1.6:
            self.hits.clear()
        self.hits.append(start)
        if len(self.hits) < 4:
            return False
        intervals = [b - a for a, b in zip(self.hits, self.hits[1:])]
        tempo = round(180 / sum(intervals))
        error = max(abs(d - self.period) for d in intervals)
        result = f"約{tempo} BPM、最大のずれは{round(error * 1000)}ミリ秒。"
        if error <= .13:
            self.success = result + "リズムぴったり！"
        else:
            self.failed = result + "もう一度、同じ間隔で挑戦してね。"
        return bool(self.success)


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
