"""Time-based games for the USB sensor stream."""
from math import atan2, hypot, remainder, sin, tau

from play_requests import request_key


def matches(factory):
    names = (factory.title,) + getattr(factory, "aliases", ())
    commands = {name + suffix for name in names for suffix in ("", "を始めて")}
    return lambda text: request_key(text) in commands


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



class Morse(Round):
    title = "モールスゲーム"
    intro = "明るい場所で影を短く3回、長く3回、短く3回！"
    success = "SOSを受信したよ！"
    signal = "・・・ーーー・・・"

    def reset(self):
        self.bright = None
        self.dark = None
        self.received = ""

    def step(self, now, dt, f):
        if self.bright is None:
            if f.light >= 55:
                self.bright = f.light
            else:
                self.hint = "LEDを明るい方へ向けてね"
            return
        if self.dark is None and f.light < .35*self.bright:
            self.dark = now
        if self.dark is not None and f.light >= .7*self.bright:
            width = now - self.dark
            self.dark = None
            if .08 <= width <= 2:
                self.received += "・" if width < .5 else "ー"
                if not self.signal.startswith(self.received):
                    self.received = ""
                    self.hint = "惜しい！ 最初の短い3回から"
                    return
            elif width > 2:
                self.received = ""
        self.hint = f"{self.received}　次は{self.signal[len(self.received):]}　長音は0.5秒以上"
        return self.received == self.signal


class SnowCatch(Round):
    title = "雪キャッチゲーム"
    intro = "左・水平・右に傾けて雪を3個キャッチ！"
    success = "雪を3個集めたよ！"
    lanes = (-1, 1, 0, 1, -1, 0)

    def reset(self):
        self.caught = self.turn = 0
        self.height = 1.

    def step(self, now, dt, f):
        lane = 1 if f.x > 310 else -1 if f.x < -310 else 0
        self.height -= dt / (2.4 - self.caught*.35)
        if self.height <= 0:
            if lane == self.lanes[self.turn] and 800 <= hypot(f.x, f.y, f.z) <= 1200:
                self.caught += 1
                if self.caught == 3:
                    return True
            self.turn = (self.turn+1) % len(self.lanes)
            self.height += 1
        place = ("左", "中央", "右")
        target = place[1+self.lanes[self.turn]]
        self.hint = f"雪 {target}　高さ {self.height:.0%}　かご {place[lane+1]}　{self.caught}/3"


class Snowman(Round):
    title = "雪だるまゲーム"
    intro = "雪だるまが倒れる方と逆に傾けて、6秒支えてね！"
    success = "雪だるまが立ったよ！"

    def reset(self):
        self.angle = .18
        self.speed = self.elapsed = 0.

    def step(self, now, dt, f):
        if not 800 <= hypot(f.x, f.y, f.z) <= 1200:
            self.reset()
            self.hint = "ゆっくり傾けてね。"
            return
        self.elapsed += dt
        tilt = max(-1., min(1., f.x / 600))
        while dt > 0:
            h = min(dt, .02)
            # Unstable equilibrium, air resistance and a small side wind.
            wind = .28 * sin(self.elapsed * 3)
            self.speed += (2.5*sin(self.angle) - 1.9*self.speed + 3*tilt + wind)*h
            self.angle += self.speed*h
            if abs(self.angle) >= .9:
                self.failed = "倒れちゃった！ 次は少し早めに戻してね。"
                return
            dt -= h
        marker = round(self.angle * 10) + 9
        line = "・" * marker + "雪" + "・" * (18-marker)
        cue = "水平" if abs(self.angle) < .08 else "← 左へ" if self.angle > 0 else "右へ →"
        self.hint = f"{line}　{cue}　あと{max(0., 6-self.elapsed):.1f}秒"
        return self.elapsed >= 6


class FigureEight(Round):
    title = "八の字ゲーム"
    intro = "傾ける方向をぐるっと一周、続いて逆向きに一周！"
    success = "八の字を描けたよ！"

    def reset(self):
        self.angle = None
        self.direction = self.total = 0

    def step(self, now, dt, f):
        if hypot(f.x, f.y) < 300 or not 800 <= hypot(f.x, f.y, f.z) <= 1200:
            self.angle = None
            self.hint = "少し傾けたまま、ゆっくり回してね。"
            return
        current = atan2(f.y, f.x)
        previous, self.angle = self.angle, current
        if previous is None:
            return
        delta = remainder(current-previous, tau)
        if abs(delta) > tau / 6:
            self.reset()
            self.hint = "もっとゆっくり最初から！"
            return
        if self.direction:
            self.total = max(0., self.total - self.direction * delta)
            if self.total >= tau-.04:
                return True
        else:
            self.total += delta
            if abs(self.total) >= tau-.04:
                self.direction = 1 if self.total > 0 else -1
                self.total = 0
        action = "反対向き" if self.direction else "好きな向き"
        self.hint = f"{action}に一周　{abs(self.total)/tau:.0%}"


class RhythmRelay(Round):
    title = "リズムリレー"
    intro = "一人目は光のドラムで4拍、二人目も同じリズムで！"
    duration = 55
    success = "リズムがつながったよ！"

    def reset(self):
        from host_games import LightDrums
        self.part = LightDrums(self.deadline - self.duration)
        self.reference = ()
        self.switch = None

    def step(self, now, dt, f):
        from host_games import LightDrums
        if self.switch is not None and now - self.switch < 1.2:
            return
        if not self.part.sample(now, f):
            self.hint = ("二人目　" if self.reference else "一人目　") + self.part.hint
            return
        offsets = self.part.offsets
        intervals = tuple(b-a for a, b in zip(offsets, offsets[1:]))
        pattern = tuple(t / offsets[-1] for t in intervals)
        if not self.reference:
            self.reference = pattern
            self.hint = "交代！ " + "・".join(f"{t:.2f}秒" for t in intervals)
            self.part = LightDrums(now)
            self.switch = now
            return
        error = max(abs(a-b) for a, b in zip(pattern, self.reference))
        if error > .09:
            self.failed = f"最も違った拍の長さは全体の{error:.0%}。もう一度挑戦！"
            return
        self.success = f"リレー成功！ 最大のずれは全体の{error:.0%}"
        return True


class Vault(Round):
    title = "金庫ゲーム"
    aliases = ("ダイヤルゲーム", "キンコゲーム", "きんこゲーム")
    intro = "左右の傾きで数字を合わせ、手でLEDを隠すと決定！"
    success = "金庫が開いたよ！"
    code = (2, 5, 1)
    duration = 45

    def reset(self):
        self.light = None
        self.armed = True
        self.dial = self.index = 0

    def step(self, now, dt, f):
        if self.light is None:
            if f.light < 60:
                self.hint = "まずLEDを明るい方へ！"
                return
            self.light = f.light
        if not self.armed:
            self.armed = f.light > self.light * .7
        elif f.light < self.light * .32:
            self.armed = False
            if round(self.dial) % 10 == self.code[self.index]:
                self.index += 1
                if self.index == len(self.code):
                    return True
            else:
                self.hint = "違う数字だよ。手を離してもう一度！"
                return
        elif abs(f.x) > 120 and 800 <= hypot(f.x, f.y, f.z) <= 1200:
            self.dial = (self.dial + dt*max(-2., min(2., f.x/300))) % 10
        self.hint = f"{self.index+1}桁目　目標 {self.code[self.index]}　今 {round(self.dial)%10}"


class Cup:
    title = "クリスマス大会"
    intro = "雪キャッチ → 八の字 → 金庫　3種目を完走しよう！"
    courses = (SnowCatch, FigureEight, Vault)
    failed = ""
    success = "全3種目クリア！"

    def __init__(self, now):
        self.deadline = now + 105
        self.started = now
        self.splits = []
        self.index = 0
        self.hint = self.intro
        self.next_at = now
        self.current = self.courses[0](now)

    def sample(self, now, frame):
        if self.index == len(self.courses):
            return True
        if now < self.next_at:
            return False
        if not self.current.sample(now, frame):
            self.failed = self.current.failed
            self.hint = f"{self.index+1}/3　{self.current.title}\n{self.current.hint}"
            return False
        self.splits.append(now - self.next_at)
        self.index += 1
        if self.index == len(self.courses):
            self.elapsed = now - self.started
            times = "・".join(f"{t:.1f}" for t in self.splits)
            self.success = f"完走 {self.elapsed:.1f}秒　各種目 {times}秒（合計は準備時間込み）"
            return True
        # The gesture that cleared a course must not set up the next one.
        self.next_at = now + 2
        self.current = self.courses[self.index](self.next_at)
        self.hint = f"区間 {self.splits[-1]:.1f}秒　次は{self.current.title}　{self.current.intro}"
        return False


GAMES = {
    "cup": (Cup, matches(Cup)),
    "vault": (Vault, matches(Vault)),
    "relay": (RhythmRelay, matches(RhythmRelay)),
    "figure_eight": (FigureEight, matches(FigureEight)),
    "snowman": (Snowman, matches(Snowman)),
    "catch_snow": (SnowCatch, matches(SnowCatch)),
    "morse": (Morse, matches(Morse)),
    "curling": (Curling, matches(Curling)),
}
