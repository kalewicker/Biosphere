"""Logical payload estimates and canonical output bounds for the pinned SUB16 CPU cases."""

from .plan import encode, require


def size(value):
    return len(encode(value).encode())


def forecast(key, data, plan=None):
    """Count packed buffers. Object overhead and worker RSS are separate measurements."""
    initial = data.get("initial")
    native = {}
    if key in ("SUB01", "SUB02", "SUB04"):
        native = plan["storage"]
        model = data["model"]
        steps = data["execution"]["stop"]["at"]
        if key == "SUB04":
            # Dense competition has a mark even for an unmatched pair.
            n = len(model["initial"]["edges"])
            buffers = {
                "edge_generations": 2 * 16 * n,
                "marks": 4 * n * n,
                "claims": n,
                "pair_indices": 8 * n * n,
            }
            rows, width = steps, 256
        else:
            params = model["parameters"]
            grid = params["width"] * params["height"] * (1 if key == "SUB01" else 8)
            buffers = {"current": grid, "next": grid}
            rows, width = steps + 1, 128
        buffers["writer"] = native["writer_capacity_bytes"]
        buffers["snapshot"] = native["frame_bytes_upper_bound"]
    elif key == "SUB03":
        n, m = len(initial["vertices"]), len(initial["links"])
        # Three IDs, type, payload and optional weight. Allow a second sort buffer.
        buffers = {
            "link_generations": 2 * 40 * m,
            "sort": 40 * m,
            "offsets": 8 * (n + 1),
            "counts": 8 * n,
        }
        rows, width = n, 128
    elif key == "SUB05":
        n = len(initial["bodies"])
        pairs = min(initial["pair_cap"], n * (n - 1) // 2)
        buffers = {
            "states": 2 * (64 * n + 32 * len(initial["bonds"])),
            "forces": 16 * n,
            "pairs": 16 * pairs,
            "sort": 16 * pairs,
            "positions": 16 * n * (data["steps"] + 1),
        }
        rows, width = n * (data["steps"] + 1), 160
    elif key == "SUB06":
        actions = data["phase"]["actions"]
        requests = sum(len(a.get("requests", [])) for a in actions)
        messages = sum(len(a.get("send", [])) for a in actions)
        rows = len(initial["agents"]) + sum("birth" in a for a in actions)
        width = 256
        buffers = {
            "initial": size(initial),
            "proposal": size(initial) + rows * width,
            "request_order": 8 * requests,
            "deliveries": 256 * messages,
        }
    elif key == "SUB07":
        model = data["model"]
        rows, width = len(model["transitions"]), 192
        postings = sum(len(t["consume"]) + len(t["produce"]) for t in model["transitions"].values())
        buffers = {
            "stock_generations": 16 * len(model["stocks"]),
            "decision_order": 8 * rows,
            "posting_deltas": 8 * postings,
            "model": size(model),
        }
    elif key == "SUB08":
        # Parent and child, byte tape, draft and inbox with their declared capacities.
        buffers = {"programs": 4 * len(initial["code"]), "tapes": 2 * (256 + 256 + 64)}
        rows, width = 2, 2304
    elif key == "SUB09":
        units, edges = initial["units"], initial["edges"]
        n, m = len(units), len(edges)
        depth = 1 + max((edge["delay"] for edge in edges), default=0)
        buffers = {
            "units": 48 * n,
            "links": 40 * m,
            "sort": 40 * m,
            "history": 8 * n * depth,
            "index": 4 * (n + 1) + 12 * m,
            "input_modulation_next": 24 * n,
            "activity": 8 * n * len(data["steps"]),
        }
        rows, width = n * len(data["steps"]), 128
    elif key == "SUB10":
        # Three outgoing handles at most, and the traversal bounds pending + visited.
        cap = data["visit_cap"]
        queue = min(cap, max(plan["nodes"], 3 ** min(data["unfold_depth"], 21)))
        buffers = {
            "expansion": max(
                [plan["peak_live_bytes"]]
                + [a["workspace_bytes"] for a in plan["attempts"] if a["admitted"]]
            ),
            "snapshot": plan["checkpoint_bytes"],
            "seen": plan["nodes"],
            "queue": 12 * queue,
        }
        native = {"checkpoint_bytes": plan["checkpoint_bytes"], "nodes": plan["nodes"]}
        rows, width = 2, 320
    elif key == "SUB11":
        from engines.mesh.solver import Mesh

        estimate = Mesh(data).estimate
        n = estimate["vertices"]
        buffers = {
            "positions": 16 * n * estimate["position_buffers"],
            "velocities": 16 * n,
            "corrections": 16 * estimate["max_endpoint_corrections"],
            "geometry": 8 * (estimate["faces"] + estimate["edges"]),
        }
        native = {"compact_report_bytes_bound": estimate["compact_report_bytes_bound"]}
        rows, width = n, 128
    elif key == "SUB12":
        from engines.symbolic.reducer import Arena, validate

        estimate = Arena(validate(data)).estimate()
        limits = estimate["limits"]
        rows, width = limits["nodes"], 256
        buffers = {
            "arena": rows * 128,
            "intern_indices": 8 * rows,
            "path": 4 * limits["depth"],
            "occurrences": 8 * limits["occurrences"],
        }
        native = {"compact_report_bytes_bound": estimate["compact_report_bytes_bound"]}
    else:
        raise ValueError("unknown family")
    # One compact JSON array, including brackets and separators. Endpoints are
    # small except for the per-vertex map, neural series and bounded VM tape.
    endpoint = 128
    if key == "SUB03":
        endpoint += 32 * rows
    elif key == "SUB08":
        endpoint += 4 * 256
    elif key == "SUB09":
        endpoint += 32 * rows
    trace = 2 + rows * (width + 1)
    buffers.update(input_json=size(data), row_conversion=width, endpoint_conversion=endpoint)
    if "compact_report_bytes_bound" in native:
        buffers["report"] = native["compact_report_bytes_bound"]
    return {
        "buffers": buffers,
        "workspace_bytes": sum(buffers.values()),
        "native": native,
        "endpoint_bytes_bound": endpoint,
        "rows_bound": rows,
        "row_bytes_bound": width,
        "trace_bytes_bound": trace,
    }


def verify(plan, endpoint, rows, report):
    require(len(rows) <= plan["rows_bound"], "trace row count exceeded")
    require(all(size(row) <= plan["row_bytes_bound"] for row in rows), "trace row size exceeded")
    require(size(rows) <= plan["trace_bytes_bound"], "trace bytes exceeded")
    require(size(endpoint) <= plan["endpoint_bytes_bound"], "endpoint bytes exceeded")
    native = plan["native"]
    if "compact_report_bytes_bound" in native:
        require(size(report) <= native["compact_report_bytes_bound"], "native report exceeds plan")
    if "checkpoint_bytes" in native:
        require(
            all(report[k] == v for k, v in native.items()), "recursive allocation differs from plan"
        )
    return {"plan": plan, "trace_bytes": size(rows), "endpoint_bytes": size(endpoint)}


def admission(cases, workspace, trace):
    plans = [case[arm] for case in cases for arm in ("reference", "null")]
    peak = max(p["workspace_bytes"] for p in plans)
    retained = sum(p["trace_bytes_bound"] for p in plans)
    require(workspace is None or workspace >= peak, f"workspace requires {peak} bytes")
    require(trace is None or trace >= retained, f"trace requires {retained} bytes")
    return {"workspace_bytes": peak, "trace_bytes_bound": retained, "cases": cases}
