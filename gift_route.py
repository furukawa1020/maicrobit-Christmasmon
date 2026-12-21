"""Exact small delivery tours for an imaginary grid around Spark Garage."""
from collections import deque
from itertools import groupby
import re

from spoken_input import spoken_numbers
from sensor_talk import shake_count

GARAGE = "ガレージ"
ORIGIN = (0, 0)
LIMIT = 20
HOUSE = r"[ぁ-んァ-ヶ一-龥ーA-Za-z0-9]{1,6}家"
POSITION = r"[東西][0-9〇零一二三四五六七八九十百千]{1,4}[南北][0-9〇零一二三四五六七八九十百千]{1,4}"


def point(text):
    match = re.fullmatch(r"([東西])([0-9]+)([南北])([0-9]+)", spoken_numbers(text))
    if match:
        x = int(match[2]) * (1 if match[1] == "東" else -1)
        y = int(match[4]) * (1 if match[3] == "北" else -1)
        if max(abs(x), abs(y)) <= LIMIT:
            return x, y


def reachable(start, blocked):
    costs = {start: 0}
    pending = deque([start])
    while pending:
        x, y = pending.popleft()
        for u, v in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if (max(abs(u), abs(v)) <= LIMIT and (u, v) not in blocked
                    and (u, v) not in costs):
                costs[u, v] = costs[x, y] + 1
                pending.append((u, v))
    return costs


def directions(destination, blocked):
    # Follow the decreasing distance field. Continue straight on ties.
    cost = reachable(destination, blocked)
    if ORIGIN not in cost:
        raise RouteError("通行止めでそこまで行けないのだ。")
    x, y = ORIGIN
    path = []
    axes = {"東": (1, 0), "西": (-1, 0), "北": (0, 1), "南": (0, -1)}
    while (x, y) != destination:
        forward = path[-1:] + list(axes)
        for step in forward:
            dx, dy = axes[step]
            if cost.get((x+dx, y+dy)) == cost[x, y] - 1:
                x, y = x+dx, y+dy
                path.append(step)
                break
    return [(step, len(list(run))) for step, run in groupby(path)]


def distances(points, blocked):
    if blocked:
        table = {}
        for name, point in points.items():
            costs = reachable(point, blocked)
            if any(p not in costs for p in points.values()):
                raise RouteError("通行止めで行けない家があるよ。道路を開けてね。")
            table[name] = {k: costs[p] for k, p in points.items()}
        return table
    return {a: {b: abs(x-u)+abs(y-v) for b, (u, v) in points.items()}
            for a, (x, y) in points.items()}


class Tour:
    """Subset dynamic program. Every path pays for the final return home."""

    def __init__(self, houses, blocked=frozenset()):
        self.names = tuple(houses)
        self.full = (1 << len(self.names)) - 1
        self.distance = distances({GARAGE: ORIGIN, **houses}, blocked)
        self.cache = {}

    def best(self, mask, start=GARAGE):
        if not mask:
            return self.distance[start][GARAGE], ()
        if (start, mask) not in self.cache:
            candidates = []
            for i, name in enumerate(self.names):
                bit = 1 << i
                if mask & bit:
                    steps, route = self.best(mask ^ bit, name)
                    candidates.append((self.distance[start][name] + steps, (name,) + route))
            self.cache[start, mask] = min(candidates)
        return self.cache[start, mask]


    @staticmethod
    def groups(mask):
        # Each partition appears just once by fixing its lowest bit.
        first = mask & -mask
        part = mask
        while part:
            if part & first:
                yield part
            part = (part - 1) & mask

    def reloads(self, limit):
        # Removing any nonempty group always yields a smaller bit mask.
        costs = [(0, ())]
        for mask in range(1, self.full + 1):
            options = []
            for group in self.groups(mask):
                if group.bit_count() <= limit:
                    trip, names = self.best(group)
                    tail, rest = costs[mask ^ group]
                    options.append((trip+tail, (names, *rest)))
            costs.append(min(options, key=lambda item: (item[0], len(item[1]))))
        return costs[-1]

    def tandem(self):
        def evaluate(group):
            a, left = self.best(group)
            b, right = self.best(self.full ^ group)
            return max(a, b), a + b, left, right

        return min(evaluate(part) for part in self.groups(self.full) if part != self.full)


class RouteError(Exception):
    """A route cannot be computed on the current map."""


class Delivery:
    """Checkpoints hold absolute counter values for one trip."""

    def __init__(self, plan, count):
        self.last = count
        steps, names = plan.best(plan.full)
        if steps + count > 255:
            raise RouteError("途中で回数が上限を超えるよ。短い経路で試してね。")
        self.stops = deque()
        current = GARAGE
        for name in (*names, GARAGE):
            count += plan.distance[current][name]
            self.stops.append((name, count))
            current = name

    def progress(self, count):
        self.last = count
        delivered = []
        while self.stops and count >= self.stops[0][1]:
            delivered.append(self.stops.popleft()[0])
        if not self.stops:
            return "全部届けてガレージに帰ったよ！配達完了なのだ！"
        prefix = "、".join(delivered) + "に到着！" if delivered else ""
        name, target = self.stops[0]
        return f"{prefix}{name}まであと{target-count}回だよ。"


class GiftRoute:
    def __init__(self):
        self.houses = {}
        self.blocked = set()
        self.trip = None

    def plan(self):
        if not self.houses:
            raise RouteError("「赤い家は東3北2」で配達先を教えてね！")
        return Tour(self.houses, self.blocked)

    def reply(self, key, context):
        if key == "配達地図を消して":
            self.houses.clear()
            self.blocked.clear()
            self.trip = None
            return "配達地図を白紙に戻したよ。"
        barrier = re.fullmatch(rf"({POSITION})(は通行止め|の通行止めを解除して)", key)
        if barrier:
            location = point(barrier[1])
            if location is None:
                return "そこは地図の外なのだ。"
            if barrier[2].startswith("の"):
                if location not in self.blocked:
                    return "そこはもともと通れるよ！"
                self.blocked.remove(location)
                self.trip = None
                return "通行止めを解除したのだ！"
            if location == ORIGIN or location in self.houses.values():
                return "建物の場所を通行止めにはできないのだ。"
            if location not in self.blocked:
                self.blocked.add(location)
                self.trip = None
            return "そこは通行止めだね。迂回するよ！"
        register = re.fullmatch(rf"({HOUSE})は({POSITION})", key)
        if register:
            name, location = register[1], point(register[2])
            if location is None:
                return "東西も南北もガレージから20歩以内にしてね。"
            if location in self.blocked:
                return "そこは通行止めだから家は置けないのだ。"
            if location == ORIGIN or location in self.houses.values():
                return "その場所にはもう建物があるのだ。"
            if name not in self.houses and len(self.houses) >= 8:
                return "配達先は8軒までなのだ。"
            self.houses[name] = location
            self.trip = None
            return f"{name}を地図に描いたよ。これで{len(self.houses)}軒なのだ。"
        try:
            return self.route(key, context)
        except RouteError as error:
            return str(error)

    def route(self, key, context):
        if key in ("別便にするならどの家", "別便にするならどの家がいい"):
            if len(self.houses) < 2:
                return "比べるには家を2軒以上登録してね。"
            plan = self.plan()
            full, _ = plan.best(plan.full)
            shortest, name = min((plan.best(plan.full ^ (1 << i))[0], name)
                                 for i, name in enumerate(plan.names))
            if shortest == full:
                return "どの家を別便にしても、今回は短くならないのだ。"
            return f"{name}を別便にすると、残りは{shortest}歩。{full-shortest}歩短くなるよ！"
        guide = re.fullmatch(rf"({HOUSE})までの道順(?:は|を教えて)?", key)
        if guide:
            name = guide[1]
            if name not in self.houses:
                return f"{name}が地図にないのだ。"
            legs = directions(self.houses[name], self.blocked)
            steps = "、".join(f"{d}に{n}歩" for d, n in legs)
            return f"ガレージから{steps}で{name}だよ！"
        if key in ("配達に出発", "配達に出発して"):
            self.trip = None
            count = shake_count(context)
            if count is None:
                return "振った回数が必要だよ。本体をつないでね。"
            self.trip = Delivery(self.plan(), count)
            return self.trip.progress(count) + "振って「配達の確認」と言ってね！"
        if key in ("配達の確認", "配達を確認して"):
            if self.trip is None:
                return "「配達に出発」で始めてね。"
            count = shake_count(context)
            if count is None or count < self.trip.last:
                self.trip = None
                return "回数が追えないよ。「配達に出発」からやり直してね！"
            answer = self.trip.progress(count)
            if not self.trip.stops:
                self.trip = None
            return answer
        if spoken_numbers(key) in ("そり2台で配達して", "ソリ2台で配達して"):
            if len(self.houses) < 2:
                return "そりを2台出すには2軒以上教えてね！"
            longest, _, left, right = self.plan().tandem()
            return f"1台目は{'、'.join(left)}。2台目は{'、'.join(right)}。長い方は{longest}歩！"
        capacity = re.fullmatch(r"1度に([0-9]{1,3})軒ずつ配達して", spoken_numbers(key))
        if capacity:
            limit = int(capacity[1])
            if not limit:
                return "1軒以上で指定してね。"
            steps, groups = self.plan().reloads(limit)
            visits = "。次は".join("、".join(names) for names in groups)
            return f"{len(groups)}便で最短{steps}歩。{visits}の順だよ！"
        first = re.fullmatch(rf"({HOUSE})を最初に配達して", key)
        if first:
            name = first[1]
            if name not in self.houses:
                return f"{name}が地図にないのだ。"
            plan = self.plan()
            remaining = plan.full ^ (1 << plan.names.index(name))
            steps, rest = plan.best(remaining, name)
            steps += plan.distance[GARAGE][name]
            best, _ = plan.best(plan.full)
            route = "、".join((name, *rest))
            return f"{route}。合計{steps}歩、最短との差は{steps-best}歩だよ！"
        if key in ("最短の配達順は", "最短の配達順を教えて"):
            plan = self.plan()
            steps, order = plan.best(plan.full)
            return f"{'、'.join(order)}。ガレージに戻って最短{steps}歩だよ！"
        return None
