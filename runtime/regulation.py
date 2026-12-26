"""Delayed store feedback and a controlled transfer of exposure memory in E08."""

import json
from dataclasses import asdict, replace
from fractions import Fraction as Q
from pathlib import Path

from engines.coupled import ledger, world
from engines.coupled.study import digest, encode

from .plan import file_id, integer, name, read, require, unique

NOMINAL = Q(1, 8)
BAND = Q(1, 2)
LATCH = Q(3, 2)
PRIME_STOP = 9
POLICIES = ("native", "constant", "reset", "unexposed", "exposed")
REPLAY = ("native", "unexposed", "exposed")


def design(config):
    require(
        isinstance(config, dict)
        and set(config) == {"schema", "reserve", "hold", "prime", "challenges"}
        and config["schema"] == "biosphere.regulation.v1",
        "expected regulation v1",
    )
    integer(config["reserve"], 2, world.CAP - 3)
    integer(config["hold"], 1, world.STOP)
    challenges = config["challenges"]
    require(
        isinstance(challenges, dict) and 1 <= len(challenges) <= 8, "expected 1 to 8 challenges"
    )
    for key in challenges:
        require(name(key) != "sham", "reserved challenge name")
    for events, stop in [
        (config["prime"], PRIME_STOP - 1),
        *((v, world.STOP) for v in challenges.values()),
    ]:
        require(isinstance(events, list) and 1 <= len(events) <= stop, "invalid schedule length")
        previous = 0
        for event in events:
            require(
                isinstance(event, list) and len(event) == 2, "expected [tick, signed half units]"
            )
            tick, dose = event
            integer(tick, previous + 1, stop)
            integer(dose, -12, 12)
            require(dose != 0, "zero dose")
            previous = tick
    return {
        "config": config,
        "world": world.DESIGN,
        "band": BAND,
        "prime_stop": PRIME_STOP,
        "memory_threshold": LATCH,
        "dose_unit": Q(1, 2),
        "nominal": NOMINAL,
        "policies": POLICIES,
        "open_loop": REPLAY,
        "runs": 2 + (1 + len(challenges)) * (len(POLICIES) + len(REPLAY)),
        "implementation": {
            p.name: file_id(p) for p in map(Path, (__file__, world.__file__, ledger.__file__))
        },
    }


def target(config, tick):
    # Nominal intake of one per tick, with two processed on even ticks.
    return config["reserve"] + tick % 2


def start(config):
    state = world.initial("reference")
    return replace(
        state, agents=tuple(replace(a, store=Q(config["reserve"])) for a in state.agents)
    )


def command(error, memory):
    if abs(error) <= BAND:
        return NOMINAL
    step = Q(1 + memory, 32)
    return NOMINAL + step if error > 0 else NOMINAL - step


def run(config, events, policy, bits, tape=None, conditioning=False, reverse=False):
    state = start(config)
    initial = digest(asdict(state))
    schedule = dict(events)
    rows = []
    memory = list(bits)
    for tick in range(1, (PRIME_STOP if conditioning else world.STOP) + 1):
        old = state
        state, receipt = world.step(old, reverse=reverse)
        balance = receipt["ledger"]
        requested = Q(schedule.get(tick, 0), 2)
        agents = []
        samples = []
        for i, (prior, a) in enumerate(zip(old.agents, state.agents, strict=True)):
            # All commands use committed inputs. E08 has already applied the previous command.
            error = target(config, tick - 1) - prior.store
            next_command = a.command
            if tape is not None:
                next_command = tape[tick - 1]["agents"][i]["next"]
            elif policy == "constant":
                next_command = NOMINAL
            elif policy != "native" and tick % world.CLOCK["regulator"] == 0:
                if conditioning and abs(error) >= LATCH:
                    memory[i] = 1
                next_command = command(error, memory[i])
            delivered = max(-a.store, min(requested, world.CAP - a.store))
            store = a.store + delivered
            agents.append(replace(a, store=store, command=next_command))
            processed = a.tokens - prior.tokens
            samples.append(
                {
                    "processed": processed,
                    "intake": a.store + processed - prior.store,
                    "store": store,
                    "error": target(config, tick) - store,
                    "sensed": error,
                    "applied": prior.command,
                    "next": next_command,
                    "delivered": delivered,
                    "memory": memory[i],
                }
            )
        state = replace(state, agents=tuple(agents))
        after = sum(state.field) + sum(a.store for a in agents)
        net = sum(x["delivered"] for x in samples)
        residual = (
            balance["before"]
            + balance["source"]
            + net
            - balance["processed"]
            - balance["shock"]
            - after
        )
        require(residual == 0, "regulation balance mismatch")
        rows.append(
            {
                "tick": tick,
                "agents": samples,
                "requested_per_agent": requested,
                "state_sha256": digest(asdict(state)),
                "ledger": {**balance, "after": after, "disturbance": net, "residual": residual},
            }
        )
    return {
        "initial": initial,
        "initial_memory": bits,
        "final_memory": memory,
        "rows": rows,
        "trajectory_sha256": digest(rows),
    }


def recovery(rows, events, hold):
    # Each contiguous pressure episode has its own window before the next onset.
    episodes = []
    for tick, _ in events:
        if episodes and tick == episodes[-1][1] + 1:
            episodes[-1][1] = tick
        else:
            episodes.append([tick, tick])
    result = []
    for i, (first, last) in enumerate(episodes):
        end = episodes[i + 1][0] - 1 if i + 1 < len(episodes) else len(rows)
        outside = [
            r["tick"]
            for r in rows[first - 1 : end]
            if any(abs(a["error"]) > BAND for a in r["agents"])
        ]
        suffix = end - max([last, *outside])
        result.append(
            {
                "in_band_before": first == 1
                or all(abs(a["error"]) <= BAND for a in rows[first - 2]["agents"]),
                "outside_during_pressure": sum(t <= last for t in outside),
                "first": first,
                "last": last,
                "through": end,
                "outside_ticks": outside,
                "post_pressure_suffix": suffix,
                "settled_from": end - suffix + 1 if suffix >= hold else None,
                "status": "insufficient_followup"
                if end - last < hold
                else "unresolved"
                if suffix < hold
                else "recovered"
                if outside
                else "maintained",
            }
        )
    return result


def score(trial, events, hold):
    rows = trial["rows"]
    samples = [a for row in rows for a in row["agents"]]
    return {
        "absolute_error": sum(abs(a["error"]) for a in samples),
        "outside_agent_ticks": sum(abs(a["error"]) > BAND for a in samples),
        "peak_error": max(abs(a["error"]) for a in samples),
        "dose_complete": all(
            a["delivered"] == r["requested_per_agent"] for r in rows for a in r["agents"]
        ),
        "command_excursion": sum(8 * abs(a["applied"] - NOMINAL) for a in samples),
        "transferred": sum(r["ledger"]["transferred"] for r in rows),
        "processed": sum(r["ledger"]["processed"] for r in rows),
        "episodes": recovery(rows, events, hold),
    }


def contrast(left, right, sham_left, sham_right):
    a, b, x, y = [v["metrics"] for v in (left, right, sham_left, sham_right)]
    if not (a["dose_complete"] and b["dose_complete"]):
        return {"status": "clipped_dose"}
    benefit = (b["absolute_error"] - y["absolute_error"]) - (
        a["absolute_error"] - x["absolute_error"]
    )
    return {
        "raw_error_reduction": b["absolute_error"] - a["absolute_error"],
        "status": "lower_error" if benefit > 0 else "higher_error" if benefit < 0 else "tie",
        "error_reduction": benefit,
        "extra_transferred": a["transferred"] - b["transferred"],
        "extra_processed": a["processed"] - b["processed"],
        "extra_command_excursion": a["command_excursion"] - b["command_excursion"],
    }


def response(closed, opened):
    # Count departures from the sham command schedule at decision time.
    # A decision at STOP has no opportunity to affect the recorded trajectory.
    toward = away = inside = 0
    first = None
    for row, baseline in zip(closed["rows"][:-1], opened["rows"][:-1], strict=True):
        if row["tick"] % world.CLOCK["regulator"]:
            continue
        for a, b in zip(row["agents"], baseline["agents"], strict=True):
            delta = a["next"] - b["next"]
            if not delta:
                continue
            if first is None:
                first = row["tick"] + 1
            if abs(a["sensed"]) <= BAND:
                inside += 1
            elif delta * a["sensed"] > 0:
                toward += 1
            else:
                away += 1
    return {
        "first_changed_command_applied": first,
        "toward": toward,
        "away": away,
        "inside_band": inside,
    }


def experiment(config):
    zero = [0] * len(world.DESIGN["centers"])
    history = {
        k: run(config, events, "feedback", zero, conditioning=True)
        for k, events in (("unexposed", []), ("exposed", config["prime"]))
    }
    for k, h in history.items():
        h["metrics"] = score(h, config["prime"] if k == "exposed" else [], config["hold"])
    memories = {k: h["final_memory"] for k, h in history.items()}
    runs = {}
    comparisons = {}
    outcomes = {}
    for label, events in {"sham": [], **config["challenges"]}.items():
        trials = {}
        for mode in (*POLICIES, *[k + "_open" for k in REPLAY]):
            policy = mode.removesuffix("_open")
            tape = (
                (trials if label == "sham" else runs["sham"])[policy]["rows"]
                if mode != policy
                else None
            )
            trial = run(config, events, policy, memories.get(policy, zero), tape)
            trial["metrics"] = score(trial, events, config["hold"])
            trials[mode] = trial
            if mode != policy and label == "sham":
                require(trial == trials[policy], "open-loop sham mismatch")
        require(len({v["initial"] for v in trials.values()}) == 1, "physical start mismatch")
        for key, bits in memories.items():
            if bits == zero:
                require(trials[key] == trials["reset"], "memory reset mismatch")
        runs[label] = trials
        outcomes[label] = {
            key: {
                "dose_complete": trial["metrics"]["dose_complete"],
                "outside_agent_ticks": trial["metrics"]["outside_agent_ticks"],
                "absolute_error": trial["metrics"]["absolute_error"],
                "episodes": [e["status"] for e in trial["metrics"]["episodes"]],
            }
            for key, trial in trials.items()
        }
        if label != "sham":
            pairs = {k + "_feedback": (k, k + "_open") for k in REPLAY}
            pairs.update(
                memory=("exposed", "reset"),
                prior_exposure=("exposed", "unexposed"),
                vs_constant=("exposed", "constant"),
            )
            comparisons[label] = {}
            for key, (left, right) in pairs.items():
                result = contrast(
                    trials[left], trials[right], runs["sham"][left], runs["sham"][right]
                )
                if right.endswith("_open") and result["status"] != "clipped_dose":
                    result["response"] = response(trials[left], trials[right])
                comparisons[label][key] = {"left": left, "right": right, **result}
            if not history["exposed"]["metrics"]["dose_complete"]:
                comparisons[label]["prior_exposure"] = {"status": "clipped_prime"}
            elif memories["exposed"] == memories["unexposed"]:
                require(trials["exposed"] == trials["unexposed"], "equal memory mismatch")
                comparisons[label]["prior_exposure"] = {"status": "same_memory"}
    return {
        "history": history,
        "runs": runs,
        "comparisons": comparisons,
        "memory": memories,
        "outcomes": outcomes,
    }


def execute(args):
    if args.html:
        require(not args.preview, "HTML requires a completed run")
        require(
            not args.html.exists()
            and (not args.export or args.export.resolve() != args.html.resolve()),
            "expected a new, distinct HTML path",
        )
    if args.export:
        require(not args.export.exists(), "regulation export already exists")
    plan = design(json.loads(read(args.config), object_pairs_hook=unique))
    report = {"plan": plan, "plan_sha256": digest(plan), "preview": args.preview}
    require(
        args.expect_plan is None or args.expect_plan == report["plan_sha256"],
        "regulation plan digest mismatch",
    )
    if not args.preview:
        report.update(experiment(plan["config"]))
    report["sha256"] = digest(report)
    if args.html:
        from .regulation_view import render

        html = render(report)
        with args.html.open("x", encoding="utf-8") as f:
            f.write(html)
    if args.export:
        with args.export.open("x") as f:
            f.write(encode(report) + "\n")
        report.pop("runs", None)
        report.pop("history", None)
    return json.loads(encode(report))
