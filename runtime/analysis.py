"""Verified, attempt-scoped native observations for Studio analysis."""

import csv
import io
import json
import subprocess
import zipfile
from dataclasses import dataclass

from .frames import EXTENSIONS, frame_path, read_frame
from .plan import digest, encode, require


@dataclass
class Track:
    row: dict
    worker: dict
    definition: dict
    samples: dict

    @property
    def name(self):
        return f"{self.row['treatment']} · seed {self.row['seed']} · #{self.row['ordinal']}"

    def record(self, t):
        sample = self.samples[t]
        return {
            "start": t,
            "end": sample["window"][1],
            "clock": self.definition["clock"],
            "observer": self.definition["observer"],
            "units": self.definition["units"],
            "value": sample["value"],
            "status": sample["status"],
            "reason": sample["reason"],
            "actual_time": sample["actual_time"],
            "inherited": sample["inherited"],
            "right_censored": self.worker["right_censored"],
            "selected": self.worker["selected"],
            "state": self.worker["state"],
            "expected": sample["expected"],
            "observed": sample["observed"],
            "fraction": sample["fraction"],
            "ordinal": sample["ordinal"],
            "seed": self.row["seed"],
            "treatment": self.row["treatment"],
            "task": self.row["task"],
            "project_attempt": self.row["attempt"],
            "run_id": self.row["run"],
            "attempt_id": self.row["worker"],
            "frame_sha256": self.row["frames"].get(str(t)),
        }


class Dataset:
    def __init__(self, library, entry, row):
        require(row["sealed"] and row["profile"] in EXTENSIONS, "Select a sealed native worker")
        view = library.refresh(entry)
        project = library.project(entry)
        task = project.inspect(row["task"])
        attempt = next((a for a in task["attempts"] if a["id"] == row["attempt"]), None)
        require(attempt and "report" in attempt, "No sealed report for this project attempt")
        self.root = project.root
        self.result = self.root / attempt["path"] / "result"
        proc = subprocess.run(
            [library.binary / "biosphere", "observe", self.result, "--replay"],
            capture_output=True,
            timeout=60,
            check=False,
        )
        require(proc.returncode == 0, proc.stderr.decode(errors="replace")[:512] or "Replay failed")
        data = json.loads(proc.stdout)
        report = attempt["report"]
        require(
            data["schema"] == "biosphere.observations.v1"
            and data["profile"] == row["profile"]
            and data["campaign_id"] == report["campaign_id"]
            and data["study_sha256"] == report["study_sha256"],
            "Observation identity mismatch",
        )
        rows = library.streams(view, only_attempt=row["attempt"])
        roster = {r["worker"]: r for r in rows}
        require(
            len(roster) == len(rows) == len(data["attempts"])
            and row["worker"] in roster
            and roster[row["worker"]]["stream"] == row["stream"],
            "Observation roster changed",
        )
        self.observers = {}
        self.provenance = {k: v for k, v in data.items() if k != "attempts"}
        self.provenance.update(
            project_id=entry["id"],
            report_sha256=attempt["report_sha256"],
            evidence=attempt["evidence"],
            planned_runs=report["planned"],
        )
        for worker in data["attempts"]:
            r = roster.pop(worker["attempt_id"])
            require(
                r["sealed"]
                and (r["task"], r["run"], r["seed"], r["ordinal"])
                == (row["task"], worker["run_id"], worker["seed"], worker["ordinal"]),
                "Worker identity mismatch",
            )
            metadata = {
                k: v for k, v in worker.items() if k not in ("series", "resources", "activity")
            }
            for series in worker["series"]:
                definition = {k: v for k, v in series.items() if k != "samples"}
                samples = {s["window"][0]: s for s in series["samples"]}
                require(
                    samples and len(samples) == len(series["samples"]), "Invalid sample windows"
                )
                self.observers.setdefault(series["observer"], []).append(
                    Track(r, metadata, definition, samples)
                )
        for tracks in self.observers.values():
            tracks.sort(key=lambda t: t.row["worker"] != row["worker"])

    def world(self, track, t):
        sample = track.samples[t]
        if sample["status"] != "valid" or str(t) not in track.row["frames"]:
            return None
        return read_frame(self.root, track.row, t)

    def evidence(self, track, t):
        return {
            "record": track.record(t),
            "definition": track.definition,
            "worker": track.worker,
            "campaign": self.provenance,
            "report": str(self.result / "reports/summary.json"),
            "frame": str(frame_path(self.root, track.row, t))
            if str(t) in track.row["frames"]
            else None,
        }


class Interval:
    """Inclusive brush endpoints on discrete clocks. Export uses half-open windows."""

    def __init__(self, tracks, first, last):
        require(
            tracks and all(t.definition == tracks[0].definition for t in tracks),
            "Incompatible measures",
        )
        self.tracks = tracks
        self.definition = tracks[0].definition
        self.first, self.last = sorted((first, last))
        self.rows = sorted(
            (
                (t, i)
                for i, track in enumerate(tracks)
                for t in track.samples
                if self.first <= t <= self.last
            )
        )
        require(self.rows, "Empty observation interval")

    def records(self):
        return [self.tracks[i].record(t) for t, i in self.rows]

    def selection(self, provenance):
        records = self.records()
        ids = {i for _, i in self.rows}
        trials = [
            dict(track.worker, treatment=track.row["treatment"])
            for i, track in enumerate(self.tracks)
            if i in ids
        ]
        return {
            "schema": "biosphere.analysis.v1",
            "source": provenance,
            "window": [self.first, self.last + 1],
            "measure": self.definition,
            "trials": trials,
            "samples_sha256": digest(records),
            "samples": records,
        }

    def export(self, path, provenance, image=None):
        manifest = self.selection(provenance)
        records = manifest["samples"]
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
        if image is None:
            with path.open("x", encoding="utf-8", newline="") as f:
                f.write(text.getvalue())
            return
        trial_csv = io.StringIO(newline="")
        columns = (
            "run_id",
            "attempt_id",
            "treatment",
            "seed",
            "ordinal",
            "state",
            "selected",
            "reason",
            "right_censored",
            "binary_sha256",
            "manifest_sha256",
        )
        table = csv.DictWriter(trial_csv, fieldnames=columns, extrasaction="ignore")
        table.writeheader()
        table.writerows(manifest["trials"])
        with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("selection.json", encode(manifest))
            z.writestr("samples.csv", text.getvalue())
            z.writestr("trials.csv", trial_csv.getvalue())
            z.writestr("series.png", image)
