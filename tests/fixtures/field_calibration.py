"""Independent rounding check on two grids disjoint from the 9x7 F1 oracle."""
import json
import struct


def fp32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def solve(w, h, cast):
    state = {(x, y): (1., 0.) for x in range(w) for y in range(h)}
    state[0, h - 1] = (0.625, 0.1875)
    state[w // 2, 1] = (0.75, 0.125)
    for _ in range(16):
        result = {}
        for (x, y), (u, v) in state.items():
            def lap(c):
                total = 0.
                for a, b in [(x-1, y), (x+1, y), (x, y-1), (x, y+1)]:
                    total = cast(total + state[a % w, b % h][c])
                return cast(total - 4 * state[x, y][c])
            r = cast(cast(u * v) * v)
            feed = cast(.035)
            result[x, y] = (
                cast(cast(cast(u + cast(cast(.16)*lap(0))) - r) + cast(feed*cast(1-u))),
                cast(cast(cast(v + cast(cast(.08)*lap(1))) + r) - cast(cast(feed+cast(.065))*v)))
        state = result
        yield state


if __name__ == "__main__":
    for shape in [(8, 5), (13, 6)]:
        ratios = [abs(x-y)/(2e-6 + 2e-5*abs(y))
                  for a, b in zip(solve(*shape, fp32), solve(*shape, float), strict=True)
                  for site in a for x, y in zip(a[site], b[site])]
        print(json.dumps(dict(shape=shape, values=len(ratios), max_fraction=max(ratios))))
        if not all(r <= 1 for r in ratios):
            raise SystemExit(1)
