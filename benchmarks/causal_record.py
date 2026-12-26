"""Independent checks of logical CPU events against dense fixture states."""

import json
import struct
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime.plan import digest
from science.specimens.worlds import field_header, update


def check(condition, message):
    if not condition:
        raise ValueError(message)


def stencil(i, field, periodic):
    w, h = (9, 7) if field else (11, 9)
    y, x = divmod(i, w)
    offsets = (
        [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]
        if field
        else [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1), (0, 0)]
    )
    for dx, dy in offsets:
        a, b = x + dx, y + dy
        yield (b % h) * w + a % w if periodic or (0 <= a < w and 0 <= b < h) else None


def grid(events, frames, field=False, periodic=True, edit=None):
    """Check each synchronous layer against the preceding layer, including no-ops."""
    n = 63 if field else 99
    refs, live, pos = {}, {}, 0
    previous = None
    for t, raw in enumerate(frames):
        new = {}
        values = []
        for i in range(n):
            e = events[pos]
            op = ("field" if field else "life") if t else "init"
            check(e["key"] == [t, op, i], "update order")
            reads = (
                [refs[j] if j is not None else None for j in stencil(i, field, periodic)]
                if t
                else []
            )
            check(e["reads"] == reads, "stencil or producer")
            check(len(e["writes"]) == 1 and e["writes"][0]["site"] == i, "incomplete write")
            w = e["writes"][0]
            v = w["value"]
            if not field:
                if t:
                    inputs = [events[r[0]]["writes"][0]["value"] if r else 0 for r in reads]
                    count = sum(inputs[:-1])
                    check(v == int(count == 3 or (count == 2 and inputs[-1])), "Life transition")
                old = live.pop(i, None)
                check(e["destroyed"] == ([old] if old and not v else []), "death")
                if v:
                    live[i] = old or digest(["birth", e["id"], 0])
                check(
                    w.get("entity") == live.get(i)
                    and bool(w.get("created")) == bool(v and not old),
                    "lifetime",
                )
            values.append(v)
            new[i] = [pos, 0]
            pos += 1
        refs = new
        if edit is not None and t == 12:
            e = events[pos]
            check(
                e["key"] == [12, "set_cell", 37] and e["reads"] == [refs[37]] and values[37] == 1,
                "edit input",
            )
            check(
                len(e["writes"]) == 1
                and e["writes"][0]["site"] == 37
                and e["writes"][0]["value"] == edit,
                "edit output",
            )
            check(e["destroyed"] == ([] if edit else [live[37]]), "edit death")
            w = e["writes"][0]
            check(
                not w.get("created") and w.get("entity") == (live[37] if edit else None),
                "edit lifetime",
            )
            if not edit:
                del live[37]
            values[37] = edit
            refs[37] = [pos, 0]
            pos += 1
        if field:
            rebuilt = field_header(t) + b"".join(struct.pack("<II", *v) for v in values)
            if t:
                check(update(previous, t) == rebuilt, "field transition")
        else:
            rebuilt = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, periodic, t) + bytes(values)
        check(rebuilt == raw, f"frame {t} mismatch")
        previous = raw
    check(pos == len(events), "trailing event")


def graph(events, frames, grow):
    sites = [1] if grow else [10, 20, 30, 40, 50]
    refs = []
    for i, site in enumerate(sites):
        e = events[i]
        check(
            e["key"] == [0, "init", i]
            and not e["reads"]
            and len(e["writes"]) == 1
            and e["writes"][0]["site"] == site
            and e["writes"][0].get("created") is True
            and not e["destroyed"],
            "graph init",
        )
        refs.append([i, 0])
    pos = len(sites)
    cursor = sites[-1] + 1
    for t, raw in enumerate(frames):
        if t and grow:
            new = []
            for j, k in refs:
                old = events[j]["writes"][k]
                e = events[pos]
                check(
                    e["key"] == [t, "split", old["entity"]]
                    and e["destroyed"] == [old["entity"]]
                    and e["reads"] == [[j, k]],
                    "split input",
                )
                check(len(e["writes"]) == 2, "split arity")
                for slot, w in enumerate(e["writes"]):
                    check(
                        w.get("created") is True
                        and w["site"] == cursor
                        and w["value"] == old["value"]
                        and w["entity"] == digest(["birth", e["id"], slot]),
                        "split child",
                    )
                    new.append([pos, slot])
                    cursor += 1
                pos += 1
            refs = new
        elif t:
            e = events[pos]
            check(
                e["key"] == [1, "swap", 0] and e["reads"] == refs and len(e["writes"]) == 5,
                "swap batch",
            )
            check(
                e["decisions"]
                == [["accept", 10, 20], ["blocked_left", 10, 30], ["accept", 40, 50]],
                "rival",
            )
            # Accepted pairs exchange only their middle nodes. The blocked edge is preserved.
            check(not e["destroyed"], "swap destruction")
            for w, site, ref, partner in zip(
                e["writes"], sites, refs, (1, 0, 2, 4, 3), strict=True
            ):
                old = events[ref[0]]["writes"][0]
                a, _, c = old["value"]
                b = events[partner]["writes"][0]["value"][1]
                check(
                    w["site"] == site
                    and w["value"] == [a, b, c]
                    and w["entity"] == old["entity"]
                    and not w.get("created"),
                    "swap output",
                )
            refs = [[pos, k] for k in range(5)]
            pos += 1
        header = struct.pack(
            "<8s5I", b"BSHGRF01", grow, t, cursor, len(refs) - 1 if grow else 2 * t, len(refs)
        )
        writes = [events[j]["writes"][k] for j, k in refs]
        check(
            header + b"".join(struct.pack("<4I", w["site"], *w["value"]) for w in writes) == raw,
            "graph frame",
        )
    check(pos == len(events), "trailing graph event")


def compare(left, right, sham=False):
    """Compare homologous simulation updates, excluding the explicit edit."""

    def inputs(events, e, key):
        return [events[j]["writes"][k][key] for j, k in e["reads"]]

    ids = values = 0
    for a, b in zip(left, (e for e in right if e["key"][1] != "set_cell"), strict=True):
        check(a["key"] == b["key"], "correspondence")
        changed = a["id"] != b["id"]
        check(
            changed == (inputs(left, a, "version") != inputs(right, b, "version")),
            "unexplained identity",
        )
        ids += changed
        if a["writes"][0]["value"] != b["writes"][0]["value"]:
            check(inputs(left, a, "value") != inputs(right, b, "value"), "unexplained value")
            values += 1
        if sham:
            check(a["writes"] == b["writes"] and not changed, "sham drift")
    return {"updates": len(left), "changed_ids": ids, "changed_values": values}


def poison(binary, job, raw, event, field):
    """Run a real worker from a checkpoint with every non-input cell changed."""
    tick, kind, site = event["key"]
    size, header, stride = (63, 36, 8) if field else (99, 28, 1)
    keep = {r[0] % size for r in event["reads"] if r is not None}
    data = bytearray(raw)
    for i in set(range(size)) - keep:
        offset = header + i * stride
        if field:
            data[offset : offset + 8] = struct.pack("<ff", 0.125, 0.75)
        else:
            data[offset] ^= 1
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / ("restore." + kind)).write_bytes(data)
        request = dict(
            job, stop=tick, restore={"tick": tick - 1, "sha256": sha256(data).hexdigest()}
        )
        path = root / "input.json"
        path.write_text(json.dumps(request))
        subprocess.run([binary, path, root], check=True, timeout=10, capture_output=True)
        result = (root / f"{tick}.{kind}").read_bytes()
        value = event["writes"][0]["value"]
        offset = header + site * stride
        check(
            result[offset : offset + stride]
            == (struct.pack("<II", *value) if field else bytes([value])),
            "poison changed output",
        )


def suppress_birth(before, suffix):
    """Omit the (4,3) write on transition 11→12. Count live contributions forward."""
    cells = before[28:]
    check(cells[37] == 0, "expected empty pre-birth site")
    for t, frame in enumerate(suffix, 12):
        counts = [0] * 99
        for i, v in enumerate(cells):
            if v:
                y, x = divmod(i, 11)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx or dy:
                            counts[((y + dy) % 9) * 11 + (x + dx) % 11] += 1
        if t == 12:
            check(counts[37] == 3, "missing birth")
            counts[37] = 0
        cells = bytes(c == 3 or (c == 2 and v) for c, v in zip(counts, cells))
        check(cells == frame[28:], "suppression mismatch")


def identities(events, root):
    """Reconstruct identity from semantic inputs independently of producer indices."""
    for e in events:
        incoming = [events[r[0]]["writes"][r[1]] if r else None for r in e["reads"]]
        versions = [w["version"] if w else None for w in incoming]
        values = [w["value"] for w in e["writes"]]
        expected = digest(
            ["biosphere.provenance.v1", root, e["key"], versions, values, e.get("decisions")]
        )
        check(e["id"] == expected, "event identity")
        for slot, w in enumerate(e["writes"]):
            same = e["key"][1] == "set_cell" and w["value"] == incoming[0]["value"]
            check(
                w["version"] == (versions[0] if same else digest([expected, slot])), "write version"
            )
            if w.get("created"):
                check(w["entity"] == digest(["birth", expected, slot]), "birth identity")
