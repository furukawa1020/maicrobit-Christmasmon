"""Exact small delivery tours for an imaginary grid around Spark Garage."""
import re

from spoken_input import spoken_numbers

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


def distances(points):
    return {a: {b: abs(x-u)+abs(y-v) for b, (u, v) in points.items()}
            for a, (x, y) in points.items()}


class Tour:
    """Subset dynamic program. Every path pays for the final return home."""

    def __init__(self, houses):
        self.names = tuple(houses)
        self.full = (1 << len(self.names)) - 1
        self.distance = distances({GARAGE: ORIGIN, **houses})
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


class GiftRoute:
    def __init__(self):
        self.houses = {}

    def plan(self):
        if not self.houses:
            raise RouteError("「赤い家は東3北2」で配達先を教えてね！")
        return Tour(self.houses)

    def reply(self, key, context):
        if key == "配達地図を消して":
            self.houses.clear()
            return "配達地図を白紙に戻したよ。"
        register = re.fullmatch(rf"({HOUSE})は({POSITION})", key)
        if register:
            name, location = register[1], point(register[2])
            if location is None:
                return "東西も南北もガレージから20歩以内にしてね。"
            if location == ORIGIN or location in self.houses.values():
                return "その場所にはもう建物があるのだ。"
            if name not in self.houses and len(self.houses) >= 8:
                return "配達先は8軒までなのだ。"
            self.houses[name] = location
            return f"{name}を地図に描いたよ。これで{len(self.houses)}軒なのだ。"
        try:
            return self.route(key, context)
        except RouteError as error:
            return str(error)

    def route(self, key, context):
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
