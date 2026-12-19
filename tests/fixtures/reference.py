"""Generate tiny reference data with Python 3.10+ and the standard library."""
from itertools import product
import json


def life(periodic):
    w, h = 11, 9
    live = {(1, 0), (2, 1), (0, 2), (1, 2), (2, 2)}
    states = []
    for t in range(49):
        states.append(sorted(live))
        new = set()
        for x, y in product(range(w), range(h)):
            count = 0
            for dx, dy in product((-1, 0, 1), repeat=2):
                if dx == dy == 0:
                    continue
                a, b = x + dx, y + dy
                if periodic:
                    a, b = a % w, b % h
                count += (a, b) in live
            if count == 3 or (count == 2 and (x, y) in live):
                new.add((x, y))
        live = new
    return states


def field():
    w, h = 9, 7
    cells = [(1.0, 0.0)] * (w * h)
    cells[3 * w + 4] = (0.5, 0.25)
    frames = {0: cells}
    for t in range(1, 17):
        new = []
        for i, (u, v) in enumerate(cells):
            y, x = divmod(i, w)
            def lap(channel):
                sites = [(x-1, y), (x+1, y), (x, y-1), (x, y+1)]
                total = sum(cells[(b % h)*w + a % w][channel] for a, b in sites)
                return total - 4 * cells[i][channel]
            r = u * v * v
            new.append((u + 0.16 * lap(0) - r + 0.035 * (1 - u),
                        v + 0.08 * lap(1) + r - (0.035 + 0.065) * v))
        cells = new
        if t in (1, 16):
            frames[t] = cells
    return frames


def rewrite():
    old = {10: (0, 1, 2), 20: (2, 3, 4), 30: (2, 5, 6),
           40: (7, 8, 9), 50: (9, 10, 11)}
    new, used, accepted = old.copy(), set(), []
    for i, j in product(sorted(old), repeat=2):
        a, b, c = old[i]
        z, d, e = old[j]
        if c != z or b >= d or len({a, b, c, d, e}) != 5:
            continue
        if i in used or j in used:
            continue
        used.update((i, j))
        accepted.append((i, j))
        new[i], new[j] = (a, d, c), (c, b, e)
    return {"input": old, "accepted": accepted, "output": new}


torus, wall = life(True), life(False)
assert torus[4] == [(1, 3), (2, 1), (2, 3), (3, 2), (3, 3)]
assert next(t for t in range(49) if torus[t] != wall[t]) == 25
assert next(t for t in range(0, 49, 4) if torus[t] != wall[t]) == 28
assert (len(torus[-1]), len(wall[-1])) == (5, 4)
f, g = field(), rewrite()
assert abs(f[16][31][0] - 0.9885217985722544) < 1e-14
assert g["accepted"] == [(10, 20), (40, 50)]
print(json.dumps({"torus": torus, "wall": wall, "field": f, "graph": g},
                 sort_keys=True, allow_nan=False))
