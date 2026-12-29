"""Matched Life comparisons from a native fork or a verified boundary replay."""

import hashlib
import struct

from . import regions
from .frames import decode, read_frame
from .plan import digest, encode, require
from .timeline import step

ROLES = ("control", "sham", "intervention")


def fingerprint(frame):
    return hashlib.sha256(frame.raw).hexdigest()


def change_boundary(frame, periodic):
    raw = frame.raw[:16] + struct.pack("<I", periodic) + frame.raw[20:]
    return decode("life", raw, frame.tick, None)


class Comparison:
    def __init__(self, timeline, pin):
        self.timeline = timeline
        self.fork = timeline.fork
        self.start = timeline.start if self.fork else pin
        self.ticks = range(self.start, timeline.stop + 1)
        self.saved = [t for t in timeline.saved if t >= self.start]
        self.saved_set = set(self.saved)
        self.cache = {}
        if self.fork:
            by_role = {l.row["treatment"]: l for l in timeline.lanes}
            require(len(timeline.lanes) == 3 and set(by_role) == set(ROLES), "Incomplete E05 fork")
            self.lanes = [by_role[role] for role in ROLES]
            self.commands = [l.trace["journal"]["commands"] for l in self.lanes]
            control, sham, _ = self.lanes
            require(
                control.trace["sha256"] == sham.trace["sha256"]
                and control.trace["counts"] == sham.trace["counts"],
                "Sham differs from control",
            )
            self.initial = [l.recorded(self.start) for l in self.lanes]
        else:
            require(
                len(timeline.lanes) == 2 and pin in timeline.anchors and pin < timeline.stop,
                "Select a shared nonfinal checkpoint for two boundary treatments",
            )
            require(
                timeline.size // 2 * 3 * len(self.ticks) <= 500000,
                "Boundary replay exceeds 500,000 cell updates",
            )
            a, b = sorted(timeline.lanes, key=lambda l: l.row["worker"] != timeline.worker)
            source, other = a.recorded(pin), b.recorded(pin)
            require(
                source.periodic != other.periodic and source.raw[28:] == other.raw[28:],
                "Boundary treatments must share the same grid at the pin",
            )
            self.lanes = [a, a, b]
            self.initial = [
                source,
                change_boundary(source, source.periodic),
                change_boundary(source, other.periodic),
            ]
            self.commands = [
                [],
                *[
                    [
                        {
                            "operation": "set_periodic",
                            "old": source.periodic,
                            "new": f.periodic,
                            "tick": pin,
                        }
                    ]
                    for f in self.initial[1:]
                ],
            ]
            self.verify_boundary()
        self.count_change = next((t for t in self.ticks if len(set(self.counts(t))) > 1), None)
        self.grid_change = next((t for t in self.saved if self.grid_differs(t)), None)

    def grid_differs(self, tick):
        control, _, edit = self.frames(tick)
        return control.raw[28:] != edit.raw[28:]

    def verify_boundary(self):
        frames = self.initial
        for t in self.ticks:
            if t != self.start:
                frames = [step(f) for f in frames]
            require(frames[0].raw == frames[1].raw, "Replayed sham diverged")
            require([sum(f.raw[28:]) for f in frames] == self.counts(t), "Boundary count mismatch")
            if t in self.saved_set:
                require(
                    all(
                        l.recorded(t).raw == f.raw for l, f in zip(self.lanes, frames, strict=True)
                    ),
                    "Boundary replay differs from recorded grid",
                )
            self.cache[t] = frames

    def counts(self, tick):
        return [l.count(tick) for l in self.lanes]

    def frames(self, tick, replay=False):
        require(tick in self.ticks, "Outside comparison")
        if tick in self.saved_set:
            if self.fork:
                return [l.recorded(tick) for l in self.lanes]
            return self.cache[tick]
        if not replay:
            return []
        require(self.timeline.span(tick) and not self.fork, "No verified replay at this tick")
        return self.cache[tick]

    @staticmethod
    def difference(frames):
        control, sham, edit = frames
        require(control.raw == sham.raw, "Sham mismatch")
        require(
            (control.width, control.height) == (edit.width, edit.height), "Different grid sizes"
        )
        sites = []
        count = 0
        for i, (old, new) in enumerate(zip(control.raw[28:], edit.raw[28:], strict=True)):
            if old != new:
                count += 1
                if len(sites) < 64:
                    sites.append([i % control.width, i // control.width, old, new])
        return count, sites

    def undo(self, library, entry):
        require(self.fork, "Choose an E05 branch")
        ref = self.fork["reference"]
        plan = self.fork["plan"]
        parents = [
            r
            for r in library.streams(library.refresh(entry))
            if r["task"] == self.timeline.source
            and r["worker"] == ref["attempt"]
            and r["run"] == ref["run"]
        ]
        require(len(parents) == 1, "Original parent unavailable")
        parent = parents[0]
        task = regions.checkpoint(library.project(entry), parent, self.start)
        frame = read_frame(entry["path"], parent, self.start)
        require(
            task["attempts"][-1]["report"]["campaign_id"] == ref["campaign"]
            and fingerprint(frame) == ref["checkpoint_sha256"]
            and frame.raw == self.initial[0].raw,
            "Parent checkpoint mismatch",
        )
        if plan["version"] == 2:
            draft = regions.Draft.replay(frame, plan["events"])
            require(draft.plan(parent) == plan, "Edited history mismatch")
            draft = regions.Draft.replay(frame, plan["events"][:-1])
        else:
            draft = regions.Draft(frame)
        return parent, draft

    def save(self, path, ticks, replayed):
        require(len(ticks) == 3, "Missing playhead")
        cursors = []
        for i, t in enumerate(ticks):
            frames = self.frames(t, t in replayed)
            cursors.append(
                {
                    "tick": t,
                    "state": (
                        "gap"
                        if not frames
                        else "replayed"
                        if t not in self.saved or (i == 1 and not self.fork)
                        else "recorded"
                    ),
                    "sha256": fingerprint(frames[i]) if frames else None,
                }
            )
        record = {
            "version": 1,
            "kind": "native_e05" if self.fork else "boundary_cpu_replay",
            "pin": self.start,
            "fork": self.fork,
            "roles": list(ROLES),
            "commands": self.commands,
            "source_workers": [l.row["worker"] for l in self.lanes],
            "rule": "B3/S23",
            "replayed_ticks": sorted(set(ticks).intersection(replayed)),
            "inputs": [
                {
                    k: l.row[k]
                    for k in ("task", "run", "attempt", "worker", "seed", "treatment", "frames")
                }
                for l in self.timeline.lanes
            ],
            "initial_life_hex": [f.raw.hex() for f in self.initial],
            "playheads": cursors,
            "first_count": self.count_change,
            "first_saved_grid": self.grid_change,
            "plot": {
                "columns": ["tick", *ROLES],
                "unit": "live cells",
                "rows": [[t, *self.counts(t)] for t in self.ticks],
            },
            "checks": {
                "sham_matches_control": True,
                "saved_ticks": self.saved,
                "verified_replay_through": None if self.fork else self.timeline.stop,
            },
        }
        with path.open("x", encoding="utf-8") as out:
            out.write(encode({"comparison": record, "sha256": digest(record)}))
