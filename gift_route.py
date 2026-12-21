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


class GiftRoute:
    def __init__(self):
        self.houses = {}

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
        if key in ("最短の配達順は", "最短の配達順を教えて"):
            if not self.houses:
                return "「赤い家は東3北2」で配達先を教えてね！"
            plan = Tour(self.houses)
            steps, order = plan.best(plan.full)
            return f"{'、'.join(order)}。ガレージに戻って最短{steps}歩だよ！"
        return None
