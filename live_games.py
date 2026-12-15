"""USBで届いた本体の測定値だけを使う短いゲーム。"""


class MagneticGame:
    """Find a sustained change in field strength, not a compass direction."""

    title = "宝探しゲーム"
    intro = "本体を動かさずに待ってね。合図が出たら磁場の違う場所を探すのだ！"
    success = "お宝発見！"

    def __init__(self, now):
        self.deadline = now + 25
        self.last_sample = None
        self.failed = ""
        self.found = False
        self.reference = None
        self.stable_since = None
        self.direction = 0
        self.delta = 0

    @property
    def hint(self):
        if self.reference is None:
            return "基準を測っています。本体を動かさずに待ってね。"
        if self.direction:
            return "反応あり！ その場所で少し止めてね。"
        return f"ゆっくり動かして、20 µT以上違う場所を探そう。今の差は{self.delta:+d} µT"

    def sample(self, now, frame):
        if self.found or self.failed:
            return self.found
        if not frame.flags & 32:
            self.failed = "磁場のデータが届いていません。磁気センサーが使える本体で試してね。"
            return False
        if self.last_sample is not None:
            if now <= self.last_sample:
                return False
            if now - self.last_sample > .6:
                self.reference = self.stable_since = None
                self.direction = 0
        self.last_sample = now
        value = frame.mag
        if self.reference is None:
            # The same sensor value arrives in multiple USB frames. Measure
            # a stable time span and use its midpoint, not the packet mean.
            if self.stable_since is None or max(value, self.high) - min(value, self.low) > 6:
                self.stable_since = now
                self.low = self.high = value
            else:
                self.low, self.high = min(self.low, value), max(self.high, value)
                if now - self.stable_since >= .75:
                    self.reference = (self.low + self.high) // 2
                    self.delta = value - self.reference
            return False

        self.delta = value - self.reference
        direction = 1 if self.delta >= 20 else -1 if self.delta <= -20 else 0
        if direction != self.direction:
            self.direction = direction
            self.changed_since = now
        elif direction and now - self.changed_since >= .5:
            self.found = True
            self.success = f"お宝発見！ 磁場の強さが{abs(self.delta)} µT変わったのだ！"
        return self.found
