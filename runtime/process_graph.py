"""Shared environment wiring diagnostics and deterministic settlement order."""

from .plan import require


def conflict(ports, src, dst, lag):
    if dst not in ports or ports[dst]["output"]:
        return f"Unknown input {dst}"
    if not isinstance(src, str) or not ports.get(src, {}).get("output"):
        return f"Missing output for {dst}"
    a, b = ports[src], ports[dst]
    if src.split("/")[0] == dst.split("/")[0]:
        return f"Self coupling is unsupported at {dst}"
    if any(a[k] != b[k] for k in ("type", "unit")):
        return f"Port type or unit mismatch at {dst} ({a['type']} {a['unit']} → {b['type']} {b['unit']})"
    if type(lag) is not int or lag not in (0, 1):
        return f"Expected lag 0 or 1 at {dst}"
    if lag == 0 and b["type"] == "resource":
        return f"Resource settlement requires one tick of lag at {dst}"
    return None


def inspect_links(ports, links, lags):
    require(isinstance(links, dict) and isinstance(lags, dict), "Expected links and lags objects")
    inputs = {k for k, v in ports.items() if not v["output"]}
    edges = {p.split("/")[0]: [] for p in ports}
    issues = []
    for dst in sorted(inputs | links.keys() | lags.keys()):
        src = links.get(dst)
        lag = lags.get(dst, 1)
        reason = conflict(ports, src, dst, lag)
        if reason:
            issues.append((("links", dst), reason))
        elif not lag:
            edges[dst.split("/")[0]].append((src.split("/")[0], dst))
    order = []
    stack = []

    def visit(node):
        if node in order:
            return
        stack.append(node)
        for src, dst in edges[node]:
            if src in stack:
                cycle = " → ".join(reversed(stack[stack.index(src) :] + [src]))
                issues.append(
                    (("links", dst), f"Instantaneous cycle {cycle}. Set a signal lag to 1.")
                )
            else:
                visit(src)
        stack.pop()
        order.append(node)

    for node in sorted(edges):
        visit(node)
    return issues, order
