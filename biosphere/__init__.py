"""Python client for the local Biosphere runtime (Python 3.10+)."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from runtime.plan import encode, override_args
from runtime.project import Project

__all__ = ["Client", "ClientError", "Project"]

PathArg = str | Path
Document = dict[str, Any]


class ClientError(RuntimeError):
    """A native request failed before producing a usable result."""

    def __init__(self, result: subprocess.CompletedProcess):
        self.returncode = result.returncode
        super().__init__(result.stderr.strip() or f"Biosphere exited with status {self.returncode}")


def _executable() -> Path:
    runtime = Path(__file__).resolve().parents[1]
    if runtime.name == "project-runtime":
        if runtime.parent.name == "biosphere" and runtime.parent.parent.name == "share":
            return runtime.parent.parent.parent / "bin/biosphere"
        return runtime.parent / "biosphere"
    path = shutil.which("biosphere")
    if path is None:
        raise FileNotFoundError("Pass the path to the biosphere executable to Client")
    return Path(path)


def _engine(path: PathArg | None) -> list[str]:
    return [] if path is None else ["--engine", str(path)]


def _edits(values: Document | None) -> list[str]:
    return override_args({} if values is None else values)


class Client:
    """Use the paired executable for native requests and the shared scheduler for projects."""

    def __init__(self, executable: PathArg | None = None):
        path = _executable() if executable is None else Path(executable)
        self.executable = path.resolve(strict=True)
        if not self.executable.is_file():
            raise ValueError("expected a biosphere executable")

    def _call(self, *args: PathArg, campaign: bool = False) -> str:
        result = subprocess.run(
            [self.executable, *args], capture_output=True, encoding="utf-8", check=False
        )
        if result.returncode != 0 and not (campaign and result.returncode == 1):
            raise ClientError(result)
        return result.stdout

    def _campaign(self, destination: PathArg, *args: PathArg) -> Document:
        # A resource stop or failed attempt is a reportable campaign result.
        self._call(*args, campaign=True)
        return json.loads((Path(destination) / "reports/summary.json").read_bytes())

    def validate(self, recipe: PathArg, *, overrides: Document | None = None) -> None:
        self._call("validate", recipe, *_edits(overrides))

    def plan(self, recipe: PathArg, *, overrides: Document | None = None) -> Document:
        return json.loads(self._call("plan", recipe, "--dry-run", *_edits(overrides)))

    def run(
        self,
        recipe: PathArg,
        destination: PathArg,
        *,
        overrides: Document | None = None,
        engine: PathArg | None = None,
    ) -> Document:
        return self._campaign(
            destination, "run", recipe, destination, *_engine(engine), *_edits(overrides)
        )

    def resume(self, campaign: PathArg, *, engine: PathArg | None = None) -> Document:
        return self._campaign(campaign, "resume", campaign, *_engine(engine))

    def reindex(self, campaign: PathArg) -> Document:
        return self._campaign(campaign, "reindex", campaign)

    def journal(self, campaign: PathArg, *, logical: bool = False) -> Document:
        return json.loads(self._call("journal", campaign, *(["--logical"] if logical else [])))

    def query(
        self,
        campaign: PathArg,
        first: int,
        last: int,
        *,
        run: str | None = None,
        series: str | None = None,
        selected: bool = False,
    ) -> Document:
        options = []
        if run is not None:
            options.extend(["--run", run])
        if series is not None:
            options.extend(["--series", series])
        if selected:
            options.append("--selected")
        return json.loads(self._call("query", campaign, str(first), str(last), *options))

    def observe(self, campaign: PathArg, *, replay: bool = False) -> Document:
        """Read committed native observations or verify the sealed Parquet replay."""
        return json.loads(self._call("observe", campaign, *(["--replay"] if replay else [])))

    def progress(self, campaign: PathArg) -> Document:
        return json.loads(self._call("progress", campaign))

    def pause(self, campaign: PathArg) -> Document:
        return json.loads(self._call("pause", campaign))

    def inspect(self, campaign: PathArg, tick: int | str = "latest") -> list[Document]:
        return json.loads(self._call("inspect", campaign, str(tick)))

    def restore(
        self,
        campaign: PathArg,
        tick: int | str,
        destination: PathArg,
        *,
        engine: PathArg | None = None,
        patch: Document | None = None,
        edge_cap: int | None = None,
    ) -> Document:
        options = _engine(engine)
        if patch is not None:
            options.extend(["--patch", encode(patch)])
        if edge_cap is not None:
            options.extend(["--edge-cap", str(edge_cap)])
        return self._campaign(destination, "restore", campaign, str(tick), destination, *options)

    def fork(self, campaign: PathArg, plan: PathArg, destination: PathArg) -> Document:
        return self._campaign(destination, "fork", campaign, plan, destination)

    def replay(self, campaign: PathArg, destination: PathArg) -> Document:
        return self._campaign(destination, "replay", campaign, destination)

    def project(self, directory: PathArg) -> Project:
        return Project(directory, self.executable.parent)
