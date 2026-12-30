"""Paired nulls and invalid inputs derived from the frozen CPU examples."""

from copy import deepcopy

# Null intervention, independent endpoint and required invalid-input diagnostic.
CONTROLS = {
    "SUB01": (
        "Stable block",
        {"ticks": 48, "final populations": [4, 4]},
        "initial cell out of bounds",
    ),
    "SUB02": (
        "Uniform equilibrium",
        {"final center (6 decimals)": [1.0, 0.0]},
        "/model/parameters/dx expected 1",
    ),
    "SUB03": (
        "Remove links",
        {"incoming by vertex": {"8": 0, "9": 0, "10": 0}, "link visits": 0},
        "invalid graph link",
    ),
    "SUB04": ("Disconnect matches", {"candidates": 0, "accepted": 0}, "duplicate edge ID"),
    "SUB05": (
        "Disable wraparound",
        {"tick": 12, "frames": 13, "last pairs": 0},
        "particle pair budget exceeded",
    ),
    "SUB06": ("Idle phase", {"transfers": [], "births": 0}, "duplicate agent"),
    "SUB07": ("No requests", {"join requests": 0, "joins": 0}, "expected integer between 0 and 3"),
    "SUB08": (
        "Halt before copying",
        {"pause": "halted", "child tape": None},
        "invalid substrate request or checkpoint",
    ),
    "SUB09": (
        "Zero initial activity",
        {"activity": [[0.0, 0.0], [0.0, 0.0]]},
        "invalid sparse network, state or update",
    ),
    "SUB10": (
        "No expansion",
        {"stop": "horizon", "unique nodes": 3, "visits": 24},
        "invalid recursive limit",
    ),
    "SUB11": (
        "Stationary sheet",
        {"tick": 4, "areas": [1.0], "failure": None, "first vertex": [0.0, 0.0]},
        "Degenerate or inverted initial face",
    ),
    "SUB12": (
        "No equal arguments",
        {"reason": "normal", "reductions": 0, "work": 18},
        "Unknown symbol",
    ),
}


def variants(key, data):
    null, bad = deepcopy(data), deepcopy(data)
    if key == "SUB01":
        null["model"]["initial"]["cells"] = [[1, 1], [1, 2], [2, 1], [2, 2]]
        bad["model"]["initial"]["cells"][0][0] = 11
    elif key == "SUB02":
        null["model"]["initial"]["cells"][0].update(u=1.0, v=0.0)
        bad["model"]["parameters"]["dx"] = 0
    elif key == "SUB04":
        edges = null["model"]["initial"]["edges"]
        edges[0]["nodes"][2] = 12
        edges[3]["nodes"][2] = 13
        bad["model"]["initial"]["edges"][1]["id"] = 10
    elif key == "SUB03":
        null["initial"]["links"] = []
        bad["initial"]["links"][0][2] = 999
    elif key == "SUB05":
        null["initial"]["periodic"] = False
        bad["initial"]["pair_cap"] = 0
    elif key == "SUB06":
        null["phase"]["actions"] = []
        bad["initial"]["agents"][0]["id"] = "a"
    elif key == "SUB07":
        null["requests"] = {}
        bad["model"]["stocks"]["A"]["initial"] = 4
    elif key == "SUB08":
        null["initial"]["code"][0]["op"] = 0
        bad["initial"]["tape"][0] = 256
    elif key == "SUB09":
        null["initial"]["units"][0]["activity"] = 0
        bad["initial"]["edges"][0]["to"] = 999
    elif key == "SUB10":
        null["generations"] = 0
        bad["node_cap"] = True
    elif key == "SUB11":
        for vertex in null["vertices"]:
            vertex["velocity"] = [0, 0]
        bad["faces"] = [[0, 2, 1]]
    elif key == "SUB12":
        null["initial"][1][2] = ["B"]
        bad["initial"][1][2] = ["Z"]
    return null, bad


def estimate(key, data, jobs=1):
    """Dominant logical work bounds for these single-phase CPU fixtures."""
    initial = data.get("initial")
    if key in ("SUB01", "SUB02"):
        p = data["model"]["parameters"]
        return "cell updates", jobs * p["width"] * p["height"] * data["execution"]["stop"]["at"]
    if key == "SUB03":
        return "link visits", len(initial["links"])
    if key == "SUB04":
        n = len(data["model"]["initial"]["edges"])
        return "ordered candidates", n * (n - 1)
    if key == "SUB05":
        n = len(initial["bodies"])
        return "nearby pairs", data["steps"] * n * (n - 1) // 2
    if key == "SUB06":
        return "transfers", sum(len(a.get("requests", [])) for a in data["phase"]["actions"])
    if key == "SUB07":
        return "firings", sum(data["requests"].values())
    if key == "SUB08":
        return "instructions", initial["budget"]
    if key == "SUB09":
        return "edge updates", len(initial["edges"]) * len(data["steps"])
    if key == "SUB10":
        return "unfold visits", data["visit_cap"]
    if key == "SUB11":
        return "constraint visits", data["steps"] * data["iterations"] * len(data["constraints"])
    if key == "SUB12":
        return "matching work", data["limits"]["work"]
    raise ValueError("unknown family")
