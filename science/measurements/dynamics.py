"""Finite-window dynamics for complete, unit-tick binary rasters."""

import hashlib
import math

from .histograms import require


def shift(frame, width, dx, dy):
    """Translate a row-major grid on its torus."""
    dx %= width
    dy %= len(frame) // width
    if dx and width < len(frame) // width:
        moved = bytearray(len(frame))
        for x in range(width):
            moved[(x + dx) % width :: width] = frame[x::width]
        frame = bytes(moved)
    elif dx:
        rows = (frame[i : i + width] for i in range(0, len(frame), width))
        frame = b"".join(row[-dx:] + row[:-dx] for row in rows)
    offset = dy * width
    return frame[-offset:] + frame[:-offset]


def offsets(left, right, w, h):
    """All possible translations must carry one chosen minority cell to a peer."""
    live = left.count(1)
    if live != right.count(1):
        return
    if left == right:
        yield (0, 0)
    if live in (0, len(left)):
        return
    bit = int(2 * live <= len(left))
    y, x = divmod(left.index(bit), w)
    for site, value in enumerate(right):
        if value != bit:
            continue
        b, a = divmod(site, w)
        dx = (a - x + w // 2) % w - w // 2
        dy = (b - y + h // 2) % h - h // 2
        if (dx or dy) and shift(left, w, dx, dy) == right:
            yield dx, dy


def validate(frames, w, h):
    require(
        type(w) is int
        and type(h) is int
        and w > 0
        and h > 0
        and 1 <= len(frames) <= 257
        and w * h * len(frames) <= 50000,
        "invalid trajectory dimensions",
    )
    require(
        all(isinstance(f, bytes) and len(f) == w * h and max(f) <= 1 for f in frames),
        "expected complete binary frames",
    )


def recurrence(frames, width, height, periodic):
    """Measure returns to the initial state and check every phase through the last sample."""
    validate(frames, width, height)
    require(type(periodic) is bool, "invalid boundary")
    n = len(frames) - 1
    exact = next((i for i in range(1, n + 1) if frames[i] == frames[0]), None)
    period = next((i for i in range(1, n // 2 + 1) if frames[i:] == frames[:-i]), None)
    result = {
        "elapsed_ticks": n,
        "minimum_cycles": 2,
        "exact": {"first_return": exact, "period": period},
        "translation": {
            "status": "unsupported"
            if not periodic
            else "insufficient_window"
            if n < 2
            else "valid",
            "first_return": None,
            "period": None,
            "displacement": None,
        },
        "classification": "insufficient_window" if n < 2 else "no_confirmed_recurrence",
    }
    if period:
        result["classification"] = "stationary" if period == 1 else "anchored_periodic"
    if not periodic:
        return result
    reduced = result["translation"]
    for lag in range(1, n + 1):
        if 2 * lag > n and reduced["first_return"] is not None:
            break
        if (
            reduced["first_return"] is None
            and next(offsets(frames[0], frames[lag], width, height), None) is not None
        ):
            reduced["first_return"] = lag
        if lag * 2 > n or reduced["first_return"] is None:
            continue
        # A uniform phase constrains no displacement. Use a nonuniform pair if available.
        anchor = next(
            (i for i in range(len(frames) - lag) if 0 < frames[i].count(1) < width * height), 0
        )
        matches = []
        for dx, dy in offsets(frames[anchor], frames[anchor + lag], width, height):
            if all(
                i == anchor or shift(frames[i], width, dx, dy) == frames[i + lag]
                for i in range(len(frames) - lag)
            ):
                matches.append([dx, dy])
                # Prefer exact equality. Two distinct nonzero matches disprove uniqueness.
                if (dx, dy) == (0, 0) or len(matches) == 2:
                    break
        if matches:
            reduced["period"] = lag
            if len(matches) == 1:
                reduced["displacement"] = matches[0]
                if matches[0] != [0, 0]:
                    result["classification"] = "translated_periodic"
            else:
                reduced["status"] = "ambiguous_displacement"
                result["classification"] = "ambiguous_translation"
            break
    return result


def randomized_positions(frames, width, height, seed):
    """Randomize each post-initial origin while preserving the entire shape sequence."""
    validate(frames, width, height)
    require(type(seed) is int and 0 <= seed < 2**64, "invalid motion seed")
    result = [frames[0]]
    for t, f in enumerate(frames[1:], 1):
        raw = hashlib.sha256(f"motion.v1/{seed}/{t}".encode()).digest()
        result.append(
            shift(f, width, int.from_bytes(raw[:8], "little"), int.from_bytes(raw[8:16], "little"))
        )
    return result


def check_policy(size, fit, band, tolerance, hold):
    start, end = fit
    low, high = band
    require(
        all(type(x) is int for x in (start, end, low, high, tolerance, hold))
        and 0 <= start < end
        and 1 <= low < high <= size
        and 0 <= tolerance < size
        and hold >= 1,
        "invalid fit or recovery policy",
    )


def response(distance, *, size, fit, band, tolerance, hold):
    """Report log Hamming growth on the declared interval and sustained return after departure."""
    require(
        type(size) is int
        and size >= 1
        and distance
        and all(type(v) is int and 0 <= v <= size for v in distance),
        "invalid Hamming distance",
    )
    check_policy(size, fit, band, tolerance, hold)
    start, end = fit
    low, high = band
    growth = {"interval": list(fit), "band": list(band), "units": "nats_per_tick", "slope": None}
    if end > len(distance) or end - start < 3:
        growth["status"] = "insufficient_window"
    elif any(not low <= d < high for d in distance[start:end]):
        growth["status"] = "outside_band"
    else:
        center = (start + end - 1) / 2
        num = math.fsum((t - center) * math.log(distance[t]) for t in range(start, end))
        den = math.fsum((t - center) ** 2 for t in range(start, end))
        growth.update(status="valid", slope=num / den)
    departure = next((i for i, d in enumerate(distance) if d > tolerance), None)
    recovery = {
        "tolerance": tolerance,
        "hold": hold,
        "departure": departure,
        "first_return": None,
        "confirmed": None,
        "right_censored": departure is not None,
        "status": "no_departure" if departure is None else "unconfirmed",
    }
    if departure is not None:
        streak = 0
        for t in range(departure + 1, len(distance)):
            streak = streak + 1 if distance[t] <= tolerance else 0
            if streak == hold:
                recovery.update(
                    first_return=t - hold + 1, confirmed=t, right_censored=False, status="valid"
                )
                break
    return {"growth": growth, "recovery": recovery}
