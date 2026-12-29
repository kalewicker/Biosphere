"""Materialize and inspect linked descriptor archives without restarting a search."""

import json

from discovery.cells import build

from . import search
from .plan import encode, read, require, unique


def archive(project, definition=None, parent=None, identifier=None):
    require((project.root / "journal.sqlite").is_file(), "project does not exist")
    require(not (identifier and (definition or parent)), "select an archive or create one")
    with project.lease():
        with project.transaction() as state:
            require(
                state.sequence
                and state.sequence["method"] == "search.v1"
                and state.looks[-1]["stop"],
                "advance the search to a terminal decision first",
            )
        search.advance(project, state)
        spec = state.sequence["spec"]
        cohorts = [look["results"] for look in state.looks[1:]]
        archives = state.search_archives
        if identifier is not None:
            require(identifier in archives, "unknown archive")
            saved = archives[identifier]
            parent = saved["parent"]
            policy = saved["definition"]
        elif definition is not None:
            policy = json.loads(read(definition), object_pairs_hook=unique)
        else:
            require(
                spec["method"] == "quality_diversity" and parent is None,
                "provide an archive definition",
            )
            policy = {"descriptor": spec["descriptor"], "bins": spec["bins"], "model": None}
        require(parent is None or parent in archives, "unknown parent archive")
        snapshot = build(policy, spec["objective"], cohorts, archives.get(parent))
        key = snapshot["id"]
        if identifier is not None:
            require(key == identifier, "archive replay changed")
        if key in archives:
            require(encode(snapshot) == encode(archives[key]), "archive contents changed")
            return snapshot
        if parent is None:
            require(not archives, "specify a parent archive for a changed definition")
            if spec["method"] == "quality_diversity":
                require(definition is None, "materialize the original search archive first")
                expected = [r for look in state.looks[1:] for r in look["decision"]["replacements"]]
                require(
                    encode(snapshot["replacements"]) == encode(expected),
                    "search membership changed",
                )
        require(len(archives) < 32, "archive version limit reached")
        with project.transaction() as current:
            require(current.tip == state.tip, "project changed during archive replay")
            current.record("search_archive", snapshot=snapshot)
        return snapshot
