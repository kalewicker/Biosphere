"""DIS10. Freeze deterministic E11 cohorts separately from delivery accounting."""

from .protocol import EXPECTED, PLAN, PROFILE, PROFILES, digest, require

DESIGN = {
    "version": "boundary-reflection.v1",
    "objective": "maximize summed terminal live count over the registered backends",
    "tie": "ascending scene name",
    "barrier": "first validated in-lease result per task or exhausted, abstain on any exhaustion",
    "follow_up": ["x", "y"],
    "max_attempts": PLAN["max_attempts"],
    "profile": PROFILE,
}


def proposal(backend, scene, decision=None):
    key = digest([DESIGN, backend, scene])
    return {"id": key, "backend": backend, "scene": scene, "decision": decision}


class Policy:
    def __init__(self, config):
        self.backends = PROFILES[config["profile"]]
        self.initial = sorted(
            [proposal(b, s) for b in self.backends for s in EXPECTED], key=lambda p: p["id"]
        )
        self.config = {"design": DESIGN, "initial": self.initial}
        self.pending = self.initial
        self.decisions = []
        self.dispatch = {}

    def advance(self, tasks, attempts):
        if not self.pending:
            return False
        evidence = []
        bindings = []
        for candidate in self.pending:
            key = candidate["backend"], candidate["scene"]
            ids = tasks[key]
            if not ids:
                return False
            last = attempts[ids[-1]]
            accepted = last["state"] == "accepted"
            if not accepted and (last["state"] == "leased" or len(ids) < PLAN["max_attempts"]):
                return False
            evidence.append(
                {
                    "candidate": candidate["id"],
                    "backend": key[0],
                    "scene": key[1],
                    "status": "accepted" if accepted else "exhausted",
                    "observation": last["observation"] if accepted else None,
                }
            )
            bindings.append(
                {
                    "candidate": candidate["id"],
                    "attempt": ids[-1],
                    "generation": len(ids),
                    "receipt": last["receipt"] if accepted else None,
                }
            )
        stage = len(self.decisions)
        totals = {}
        complete = all(r["status"] == "accepted" for r in evidence)
        if complete:
            for row in evidence:
                scene = row["scene"]
                totals[scene] = totals.get(scene, 0) + row["observation"]["value"]
        ranking = sorted(totals, key=lambda scene: (-totals[scene], scene))
        winner = ranking[0] if ranking else None
        body = {
            "policy": digest(self.config),
            "cohort": stage,
            "previous": self.pending[0]["decision"],
            "evidence": evidence,
            "totals": totals,
            "ranking": ranking,
            "winner": winner,
            "action": "abstain" if not complete else ("reflect" if stage == 0 else "stop"),
        }
        decision = digest(body)
        children = []
        if body["action"] == "reflect":
            for backend in self.backends:
                for axis in DESIGN["follow_up"]:
                    scene = winner + "-" + axis
                    key = backend, scene
                    require(key not in tasks, "duplicate policy child")
                    child = proposal(backend, scene, decision)
                    children.append(child)
                    self.dispatch[key] = decision
                    tasks[key] = []
        self.pending = sorted(children, key=lambda p: p["id"])
        self.decisions.append(
            {"id": decision, "body": body, "bindings": bindings, "children": self.pending}
        )
        return True
