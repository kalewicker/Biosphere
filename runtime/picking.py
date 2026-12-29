"""Frame-local CPU draw IDs. Zero is background, grid tables are implicit."""

import math
import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class Subject:
    draw: int
    layer: str
    key: tuple
    parent: int = 0
    pin: int = 0

    def label(self):
        name = (
            f"Cell {self.key}"
            if isinstance(self.key[0], int)
            else f"{self.key[0].title()} {self.key[1]}"
        )
        return f"{name}   ·   {self.layer}" + (f" {self.pin}" if self.pin else "")


def mask_name(profile, mode):
    if profile == "life":
        return "Live cells"
    if profile == "field":
        return ("U", "V")[mode] + " ≥ 0.5"
    return "Repeated nodes in a triple"


def mask_tile(frame, x, y, width, height, mode):
    """Threshold raw samples before display clipping or palette quantization."""
    if frame.profile == "life":
        return frame.tile(x, y, width, height, 0)
    result = bytearray()
    for row in range(y, y + height):
        offset = 36 + (row * frame.width + x) * 8
        result.extend(
            pair[mode] >= 0.5
            for pair in struct.iter_unpack(
                "<ff", memoryview(frame.raw)[offset : offset + 8 * width]
            )
        )
    return bytes(result)


def grid_stack(frame, x, y, mode, overlay):
    margin = int(frame.periodic)
    if not (-margin <= x < frame.width + margin and -margin <= y < frame.height + margin):
        return ()
    a, b, values = frame.pick(x, y)
    base = 1 + b * frame.width + a
    stack = (Subject(base, frame.profile, (a, b)),)
    if overlay and values[mode] >= 0.5:
        top = Subject(
            base + frame.width * frame.height, mask_name(frame.profile, mode), (a, b), base
        )
        return (top, *stack)
    return stack


def graph_table(frame, mode, overlay):
    """Map compact IDs to the sampled graph, including ordered port identities."""
    nodes = dict.fromkeys(n for edge in frame.edges for n in edge[1:])
    table = {}
    for kind, ids in (("node", nodes), ("edge", [e[0] for e in frame.edges])):
        for key in ids:
            table[kind, key] = Subject(len(table) + 1, "hypergraph", (kind, key))
    for edge in frame.edges:
        eid = edge[0]
        parent = table["edge", eid]
        for pin in (0,) if mode else (1, 2, 3):
            table[eid, pin] = Subject(
                len(table) + 1, "Arrow" if mode else "Pin", parent.key, parent.draw, pin
            )
        if overlay and len(set(edge[1:])) < 3:
            for node in dict.fromkeys(edge[1:]):
                if edge[1:].count(node) > 1 and ("repeat", node) not in table:
                    parent = table["node", node]
                    table["repeat", node] = Subject(
                        len(table) + 1, mask_name(frame.profile, mode), parent.key, parent.draw
                    )
    return table


def symbol_hit(kind, dx, dy):
    if kind == "node":
        return math.hypot(dx, dy) <= 19
    return math.hypot(max(abs(dx) - 14, 0), max(abs(dy) - 14, 0)) <= 5
