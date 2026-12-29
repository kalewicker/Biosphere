"""Rebuild immutable quality archives from frozen, ordered result cohorts."""

import math
from copy import deepcopy

from runtime.plan import digest, encode, name, require

from . import descriptors
from .search import validate


def projector(model, axes):
    """Apply an optional frozen affine feature map. Calibration is in output space."""
    if model is None:
        return lambda outcomes: outcomes
    require(
        isinstance(model, dict) and model.keys() == {"version", "training_ids", "features"},
        "invalid feature model",
    )
    name(model["version"])
    training = model["training_ids"]
    require(
        isinstance(training, list)
        and 1 <= len(training) <= 1024
        and all(name(k) for k in training)
        and training == sorted(set(training)),
        "expected sorted unique model training IDs",
    )
    features = model["features"]
    require(
        isinstance(features, dict) and features.keys() == axes,
        "feature axes differ from active dimensions",
    )
    for feature in features.values():
        require(
            isinstance(feature, dict)
            and feature.keys() == {"bias", "weights"}
            and descriptors.numeric(feature["bias"]),
            "invalid affine feature",
        )
        weights = feature["weights"]
        require(
            isinstance(weights, dict)
            and 1 <= len(weights) <= 16
            and all(name(k) and descriptors.numeric(v) for k, v in weights.items()),
            "invalid feature weights",
        )

    def transform(outcomes):
        values = {}
        for axis, feature in features.items():
            weights = feature["weights"]
            if weights.keys() <= outcomes.keys():
                values[axis] = math.fsum(
                    [feature["bias"], *(weights[k] * outcomes[k] for k in sorted(weights))]
                )
        return values

    return transform


def build(definition, objective, cohorts, parent=None):
    """One archive per definition and source. Retain losers and every displacement."""
    require(
        isinstance(definition, dict)
        and definition.keys() == {"descriptor", "bins", "model"}
        and len(encode(definition)) <= 262144,
        "invalid archive definition",
    )
    scale = descriptors.fit(definition["descriptor"])
    edges = descriptors.bin_edges(definition["bins"], scale)
    transform = projector(definition["model"], scale["bounds"].keys())
    require(cohorts and all(cohorts) and sum(map(len, cohorts)) <= 1024, "invalid archive cohorts")
    members = {}
    champions = {}
    history = []
    source = []
    for index, rows in enumerate(cohorts):
        entries = {}
        for row in rows:
            validate(row)
        ordered = sorted(rows, key=lambda r: r["id"])
        source.append(digest(ordered))
        for row in ordered:
            key = row["id"]
            require(key not in members, "duplicate archive candidate")
            outcomes = row["outcomes"]
            member = members[key] = {"cohort": index, "result": digest(row)}
            if not all(row["validity"].values()):
                member["excluded"] = "invalid"
                continue
            if objective not in outcomes:
                member["excluded"] = "missing_objective"
                continue
            point = descriptors.normalize(transform(outcomes), scale)
            if point is None:
                member["excluded"] = "incomplete_descriptor"
                continue
            member["point"] = point
            position = descriptors.cell(point, edges)
            if position is None:
                member["excluded"] = "outside_bins"
                continue
            member.update(cell=list(position), score=outcomes[objective])
            entries[key] = (position, outcomes[objective])
        champions, changes = descriptors.compete(champions, entries, index)
        history.extend(changes)
    snapshot = {
        "schema": "biosphere.cells.v1",
        "objective": name(objective),
        "source": digest(source),
        "definition": deepcopy(definition),
        "scale": scale,
        "members": members,
        "replacements": history,
        "champions": [{"cell": list(k), **winner} for k, winner in sorted(champions.items())],
        "parent": None,
    }
    if parent is not None:
        require(
            parent["id"] == digest({k: v for k, v in parent.items() if k != "id"})
            and parent["source"] == snapshot["source"]
            and parent["objective"] == objective,
            "incompatible archive parent",
        )
        require(encode(parent["definition"]) != encode(definition), "unchanged archive definition")
        snapshot["parent"] = parent["id"]
        old = {w["id"] for w in parent["champions"]}
        new = {w["id"] for w in snapshot["champions"]}
        snapshot["change"] = {
            "entered": sorted(new - old),
            "left": sorted(old - new),
            "retained": sorted(new & old),
        }
    return dict(snapshot, id=digest(snapshot))
