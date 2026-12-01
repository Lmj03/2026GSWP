"""Validate the shipped world data; never builds or launches the game."""
from dataclasses import dataclass
from collections import deque
from itertools import combinations
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Town:
    identity: str
    x: int
    y: int
    width: int
    height: int
    region: int
    security: int
    population: int
    hostiles: int

    @property
    def center(self):
        return (self.x + self.width / 2) * 8, (self.y + self.height / 2) * 8

    def contains(self, x, y):
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


def records(path):
    return [parts for line in path.read_text(encoding="utf-8-sig").splitlines()
            if (parts := line.partition("#")[0].split())]


def validate_afterglow_plan(town, core):
    rows = records(ROOT / "SimpleGame/Data/World/afterglow.layout")
    assert rows[0] == ["version", "1"]
    surfaces, planned, names = [], [], set()
    for row in rows[1:]:
        if row[0] in ("street", "plaza"):
            assert len(row) == 5
            x, y, width, depth = map(int, row[1:])
            assert width >= 2 and depth >= 2
            surfaces.append((row[0], x, y, width, depth))
        else:
            assert row[0] == "building" and len(row) == 8
            assert row[1] not in names
            names.add(row[1])
            x, y, width, depth, height = map(float, row[2:7])
            assert all(math.isfinite(v) for v in (x, y, width, depth, height))
            assert 1 <= width <= 8 and 1 <= depth <= 8 and 20 <= height <= 400
            assert 0 <= int(row[7]) <= 2
            planned.append((row[1], x, y, width, depth))
        assert x >= town.x * 8 and y >= town.y * 8
        assert x + width <= (town.x + town.width) * 8
        assert y + depth <= (town.y + town.height) * 8
    authored = [(row[1], *map(float, row[2:6])) for row in core if row[0] == "building"]

    def overlap(a, b, gap=0):
        _, x, y, width, depth = a
        _, bx, by, bw, bd = b
        return x < bx + bw + gap and x + width + gap > bx and y < by + bd + gap and y + depth + gap > by

    for building in planned:
        for other in authored:
            assert not overlap(building, other, 2), ("Core building clearance", building, other)
    for a, b in combinations(planned, 2):
        assert not overlap(a, b, 2), ("Building clearance", a, b)

    def road(x, y):
        if 0 <= x < 24 and 0 <= y < 24:
            return x % 8 in (3, 4) or y % 8 in (3, 4)
        return any(sx <= x < sx + width and sy <= y < sy + depth
                   for _, sx, sy, width, depth in surfaces)

    def clear(x, y, radius=.22):
        return not any(bx - radius < x < bx + width + radius and
                       by - radius < y < by + depth + radius
                       for _, bx, by, width, depth in planned + authored)

    cells = {(x, y) for y in range(town.y * 8, (town.y + town.height) * 8)
             for x in range(town.x * 8, (town.x + town.width) * 8)}
    roads = {p for p in cells if road(*p)}
    for x, y in roads:
        for building in planned:
            assert not overlap(building, ("road", x, y, 1, 1), .35), ("Road setback", building, x, y)

    def flood(allowed):
        reached, pending = {(12, 12)}, deque([(12, 12)])
        while pending:
            x, y = pending.popleft()
            for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if neighbor in allowed and neighbor not in reached:
                    reached.add(neighbor)
                    pending.append(neighbor)
        return reached

    walking_roads = {p for p in roads if clear(p[0] + .5, p[1] + .5)}
    assert flood(walking_roads) == walking_roads, "Disconnected walking roads"
    assert all(p in walking_roads for p in ((-16, 12), (39, 12), (12, -16), (12, 39)))
    for _, x, y, width, depth in surfaces:
        assert all((px, py) in walking_roads for py in range(y, y + depth)
                   for px in range(x, x + width)), "Blocked street or plaza"
    ground = {p for p in cells if clear(p[0] + .5, p[1] + .5)}
    assert flood(ground) == ground, "Isolated yard or inaccessible ground"
    homes = {p for p in walking_roads if p[0] % 2 == 0 and p[1] % 2 == 0 and
             not (0 <= p[0] < 24 and 0 <= p[1] < 24) and clear(p[0] + .5, p[1] + .5, .65)}
    assert len(homes) >= 70, "Insufficient distinct, clear resident positions"
    masks = {tuple(road(cx * 8 + x, cy * 8 + y) for y in range(8) for x in range(8))
             for cy in range(town.y, town.y + town.height)
             for cx in range(town.x, town.x + town.width)}
    assert len(masks) >= 12, "Repeated chunk road template"
    spanning = sum(math.floor(x / 8) != math.floor((x + width - 1e-5) / 8) or
                   math.floor(y / 8) != math.floor((y + depth - 1e-5) / 8)
                   for _, x, y, width, depth in planned)
    assert spanning >= 5, "Buildings still follow chunk boundaries"
    print(f"Afterglow plan OK: {len(planned)} lots, {len(masks)} road masks, "
          f"{sum(s[0] == 'plaza' for s in surfaces)} squares, {len(homes)} resident candidates; connected ground and four exits")


def validate():
    rows = records(ROOT / "SimpleGame/Data/World/towns.world")
    assert rows[0] == ["version", "1"]
    towns = {}
    links = []
    for row in rows[1:]:
        if row[0] == "town":
            assert len(row) == 10
            town = Town(row[1], *map(int, row[2:]))
            assert town.identity not in towns
            assert town.width == town.height == 7
            assert town.population == 70
            assert 0 <= town.hostiles <= town.population
            towns[town.identity] = town
        else:
            assert row[0] == "road" and len(row) == 3
            links.append(tuple(row[1:]))
    assert len(towns) == 7 and next(iter(towns)) == "afterglow"
    assert sum(t.population for t in towns.values()) == 490
    values = list(towns.values())
    for i, town in enumerate(values):
        for other in values[i + 1:]:
            assert not (town.x < other.x + other.width and town.x + town.width > other.x and
                        town.y < other.y + other.height and town.y + town.height > other.y)
    previous = 71
    for town in sorted(values, key=lambda t: t.security):
        assert town.hostiles < previous, "Higher security must reduce the initial hostile quota"
        previous = town.hostiles
    reached = {"afterglow"}
    unique = set()
    for _ in towns:
        for first, second in links:
            assert first in towns and second in towns and first != second
            if first in reached or second in reached:
                reached.update((first, second))
    assert reached == set(towns)
    travel_times = []
    for first, second in links:
        edge = tuple(sorted((first, second)))
        assert edge not in unique
        unique.add(edge)
        a, b = towns[first], towns[second]
        ax, ay = a.center
        bx, by = b.center
        assert (ax == bx) != (ay == by)
        if ay == by:
            gap = abs(ax - bx) - (a.width + b.width) * 4
        else:
            gap = abs(ay - by) - (a.height + b.height) * 4
        assert gap == 48, (first, second, gap)
        # Existing isometric projection: one axial tile is sqrt(32^2+16^2) pixels.
        seconds = gap * math.hypot(32, 16) / 88
        assert 18 <= seconds <= 22
        travel_times.append(seconds)
    core = records(ROOT / "SimpleGame/Data/afterglow.district")
    validate_afterglow_plan(towns["afterglow"], core)
    for row in core:
        if row[0] == "chunk":
            assert towns["afterglow"].contains(*map(int, row[1:3]))
        elif row[0] == "building":
            x, y, width, depth = map(float, row[2:6])
            for px, py in ((x, y), (x + width - 1e-5, y + depth - 1e-5)):
                assert towns["afterglow"].contains(math.floor(px / 8), math.floor(py / 8))
    for row in records(ROOT / "SimpleGame/Data/Story/act1.story"):
        if row[0] == "node":
            x, y = map(float, row[2:4])
            assert towns["afterglow"].contains(math.floor(x / 8), math.floor(y / 8))
    locale = dict(line.split("=", 1) for line in (ROOT / "SimpleGame/Data/Locale/ko.txt").read_text(encoding="utf-8-sig").splitlines() if line and not line.startswith("#"))
    assert all("town.name." + identity in locale for identity in towns)
    assert "npc.activity.10" in locale and "town.roads" in locale
    print(f"Town data OK: {len(towns)} towns, 49 chunks each, 490 NPC slots, {len(links)} connected roads")
    print(f"Road gap: 48 tiles / theoretical walk {min(travel_times):.2f} seconds; story core inside Afterglow")


if __name__ == "__main__":
    validate()
