import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from .plan import compile_plan, integer, public_plan
from .project import Project


def main():
    parser = argparse.ArgumentParser(prog="biosphere project")
    parser.add_argument("--bin", type=Path, required=True, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="action", required=True)
    from engines.assembler.world import WORLDS

    from . import controller, dynamics, information, innovation, research

    families_parser = sub.add_parser("families", help="list or verify substrate examples")
    families_parser.add_argument(
        "--backend",
        choices=("cpu", "metal", "cuda", "rocm"),
        default="cpu",
        help="require this backend for every selected family",
    )
    family_mode = families_parser.add_mutually_exclusive_group()
    family_mode.add_argument("--run", metavar="SUBxx|all")
    family_mode.add_argument(
        "--plan", metavar="SUBxx|all", help="forecast both arms without running simulations"
    )
    families_parser.add_argument(
        "--workspace-bytes", type=int, help="maximum estimated sequential payload"
    )
    families_parser.add_argument(
        "--trace-bytes", type=int, help="maximum combined compact observation bytes"
    )
    families_parser.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)
    mesh = sub.add_parser("mesh", help="advance a bounded planar triangle mesh")
    mesh.add_argument("--backend", choices=("cpu", "metal", "cuda", "rocm"), default="cpu")
    mesh.add_argument("source", type=Path)
    mesh.add_argument("previous", nargs="?", type=Path)
    symbolic = sub.add_parser(
        "symbolic", help="reduce a sorted first-order term under explicit quotas"
    )
    symbolic.add_argument("--backend", choices=("cpu", "metal", "cuda", "rocm"), default="cpu")
    symbolic.add_argument("source", type=Path)
    symbolic.add_argument("previous", nargs="?", type=Path)
    tokens = sub.add_parser("tokens", help="resolve one batch of declared token transitions")
    tokens.add_argument("--backend", choices=("cpu", "metal", "cuda", "rocm"), default="cpu")
    tokens.add_argument("source", type=Path)
    tokens.add_argument("previous", nargs="?", type=Path)
    agents = sub.add_parser("agents", help="settle one bounded agent phase")
    agents.add_argument("source", type=Path)
    agents.add_argument("--backend", choices=("cpu", "metal", "cuda", "rocm"), default="cpu")
    agents.add_argument("previous", nargs="?", type=Path)
    selection = sub.add_parser("selection", help="compare matched reproductive opportunities")
    selection.add_argument("source", type=Path)
    selection.add_argument("previous", nargs="?", type=Path)
    population = sub.add_parser("population", help="reconstruct agent lifetimes and descent")
    population.add_argument("source", type=Path)
    population.add_argument("previous", nargs="?", type=Path)
    collective = sub.add_parser("collective", help="compare group transfers and fusion controls")
    collective.add_argument("source", type=Path)
    collective.add_argument("--verify", action="store_true")
    ecology = sub.add_parser("ecology", help="audit population origins, turnover and reproduction")
    ecology.add_argument("source", type=Path)
    ecology.add_argument("--sample", nargs="*")
    curiosity = sub.add_parser("curiosity", help="compare behavioral goals with random rule search")
    curiosity.add_argument("--verify", type=Path)
    comparison = sub.add_parser("compare-models", help="compare CPU activity under matched budgets")
    comparison_mode = comparison.add_mutually_exclusive_group()
    comparison_mode.add_argument("--verify", type=Path)
    comparison_mode.add_argument("--preview", action="store_true")
    causal = sub.add_parser(
        "causal-evidence", help="separate prediction, native reads and paired interventions"
    )
    evidence_mode = causal.add_mutually_exclusive_group()
    evidence_mode.add_argument("--verify", type=Path)
    evidence_mode.add_argument("--preview", action="store_true")
    identity = sub.add_parser("identity", help="compare competing E10 object histories")
    identity.add_argument("--verify", type=Path)
    development = sub.add_parser(
        "development", help="compare adaptive learners under matched exposure"
    )
    development.add_argument("--verify", type=Path)
    learning = sub.add_parser(
        "learning", help="evaluate delayed cue transfer, retention and lesions"
    )
    learning.add_argument("--verify", type=Path)
    controller.arguments(sub)
    research.arguments(sub)

    evaluator = sub.add_parser(
        "regimes", help="evaluate persistent regimes and action prerequisites"
    )
    evaluator.add_argument("source", type=Path)
    dynamics.register(sub)
    information.register(sub)
    innovation.register(sub)

    chemistry = sub.add_parser(
        "chemistry", help="compare local and shuffled chains or run one lattice"
    )
    chemistry.add_argument("--seed", type=int, help="run one lattice instead of the panel")
    chemistry.add_argument("--side", type=int, default=8)
    chemistry.add_argument("--stock", type=int, default=36)
    chemistry.add_argument("--steps", type=int, default=48)
    chemistry.add_argument("--shuffled", action="store_true")
    chemistry.add_argument("--record", type=Path, help="persist or resume a single event archive")
    chemistry.add_argument("--export", type=Path, help="write the complete report to a new file")
    combination = sub.add_parser(
        "combination", help="screen and confirm split assembler connections"
    )
    combination.add_argument("--export", type=Path, help="write full evidence to a new file")
    autopsy = sub.add_parser("autopsy", help="run the blind assembler plateau benchmark")
    autopsy.add_argument("--export", type=Path, help="write full evidence to a new file")
    assembler = sub.add_parser(
        "assembler", help="calibrate construction measurements or inspect one planted world"
    )
    assembler.add_argument(
        "--world", choices=WORLDS, help="run one world instead of the fixed panel"
    )
    assembler.add_argument("--seed", type=int, default=41)
    assembler.add_argument("--probability", type=float, default=1.0)
    assembler.add_argument("--survival", type=int, default=2)
    assembler.add_argument("--export", type=Path, help="write full evidence to a new file")
    complexity = sub.add_parser(
        "complexity", help="measure computational depth, persistent novelty and structural reuse"
    )
    complexity.add_argument("recording", type=Path)
    complexity.add_argument("--expect", help="expected recording head digest")
    complexity.add_argument(
        "--survival", type=int, default=2, help="consecutive intervals required for confirmation"
    )
    complexity.add_argument(
        "--export", type=Path, help="write full report to a new file and print a summary"
    )
    record = sub.add_parser("record", help="durably record a verified CPU replay window")
    record.add_argument("campaign", type=Path)
    record.add_argument("--run")
    record.add_argument("--parent", type=Path, action="append", default=[])
    record.add_argument("--start", type=int, help="retained checkpoint")
    record.add_argument("--through", type=int)
    record.add_argument("--level", choices=("window", "births"), default="window")
    record.add_argument("--suppress", type=int, nargs=3, metavar=("BATCH", "LEFT", "RIGHT"))
    record.add_argument("--keep", type=int, help="include H2 paired priority experiment")
    record.add_argument("--budget-bytes", type=int, default=32 * 1024 * 1024)
    events = sub.add_parser("events", help="verify an event archive and read a segment")
    events.add_argument("recording", type=Path)
    events.add_argument("--at", type=int)
    events.add_argument(
        "--pair",
        type=int,
        nargs=2,
        metavar=("LEFT", "RIGHT"),
        help="resolve an H1 candidate and its rivals at this batch",
    )
    events.add_argument("--expect", help="expected recording head digest")
    lineage = sub.add_parser("lineage", help="compare H2 births and keyed draws after suppression")
    lineage.add_argument("campaign", type=Path)
    lineage.add_argument("--run")
    lineage.add_argument("--batch", type=int, required=True)
    lineage.add_argument("--through", type=int, required=True)
    lineage.add_argument("--keep", type=int, default=4096)
    lineage.add_argument("--threads", type=int, default=1, help="CPU priority workers (1–32)")
    lineage.add_argument(
        "--observer-sample",
        type=int,
        default=0,
        help="sample up to N live parents before each batch (0 disables)",
    )
    lineage.add_argument("--suppress", help="admitted birth ID at the next batch")
    lineage.add_argument("--export", type=Path, required=True)
    trace = sub.add_parser("trace", help="replay a bounded native CPU campaign with provenance")
    trace.add_argument("campaign", type=Path)
    trace.add_argument("--run", help="run ID or unique treatment")
    trace.add_argument("--parent", type=Path, action="append", default=[])
    trace.add_argument("--export", type=Path, required=True)
    query = sub.add_parser("slice", help="follow producer or consumer dependencies")
    query.add_argument("trace", type=Path)
    query.add_argument("event", help="event ID or zero-based index")
    query.add_argument("--direction", choices=("forward", "backward"), default="backward")
    compare = sub.add_parser("correspond", help="align updates and births across two traces")
    compare.add_argument("left", type=Path)
    compare.add_argument("right", type=Path)
    attribute = sub.add_parser("attribute", help="test Life ancestors with matched binary edits")
    attribute.add_argument("trace", type=Path)
    attribute.add_argument("event", help="outcome event ID or index")
    attribute.add_argument("--at", type=int, required=True, help="tick to intervene after")
    attribute.add_argument(
        "--object",
        choices=("component", "glider", "beacon"),
        help="select the detection containing the live event",
    )
    attribute.add_argument(
        "--endpoint",
        choices=("presence", "persistence", "structure"),
        help="object outcome (default: persistence)",
    )
    targets = attribute.add_mutually_exclusive_group()
    targets.add_argument(
        "--sites", nargs="+", type=int, help="explicit row-major sites in the slice"
    )
    targets.add_argument("--live-only", action="store_true", help="test removals only")
    targets.add_argument(
        "--members-only",
        action="store_true",
        help="remove members of the tracked object at the edit tick",
    )
    attribute.add_argument("--pairs", action="store_true", help="also test all selected pairs")
    attribute.add_argument("--preview", action="store_true")
    attribute.add_argument("--expect-plan", help="require this preview plan digest before replay")
    attribute.add_argument("--export", type=Path)
    organization = sub.add_parser(
        "organization",
        help="test Life organization, damage recovery and dependence on surrounding cells",
    )
    organization.add_argument("trace", type=Path)
    organization.add_argument("event", help="live update selecting the reference object")
    organization.add_argument("--at", type=int, required=True)
    organization.add_argument(
        "--object", choices=("component", "glider", "beacon"), default="component"
    )
    organization.add_argument(
        "--hold", type=int, default=2, help="required matching final frames after damage"
    )
    organization.add_argument("--pairs", action="store_true", help="also remove every member pair")
    organization.add_argument(
        "--probe-empty", action="store_true", help="also add cells at empty sites in the slice"
    )
    organization.add_argument("--preview", action="store_true")
    organization.add_argument("--expect-plan")
    organization.add_argument("--export", type=Path)
    organization.set_defaults(endpoint="structure", members_only=True, sites=None, live_only=False)
    regulation = sub.add_parser(
        "regulation", help="test delayed feedback, store regulation and memory in E08"
    )
    regulation.add_argument("config", type=Path)
    regulation.add_argument("--preview", action="store_true")
    regulation.add_argument("--expect-plan")
    regulation.add_argument("--export", type=Path)
    regulation.add_argument("--html", type=Path, help="write a standalone trajectory comparison")
    discover = sub.add_parser("discover")
    discover.add_argument("paths", type=Path, nargs="+")
    discover.add_argument(
        "--kind",
        choices=(
            "engine",
            "observer",
            "initializer",
            "intervention",
            "controller",
            "coupler",
            "learner",
            "process",
        ),
    )
    discover.add_argument("--capability", action="append", default=[])
    power = sub.add_parser("power", help="size a paired or factorial study without running it")
    calibrate = sub.add_parser("calibrate")
    calibrate.add_argument("project", type=Path)
    calibrate.add_argument("tasks", nargs="+")
    calibrate.add_argument("--export", type=Path)
    validate = sub.add_parser("validate-power")
    validate.add_argument("project", type=Path)
    validate.add_argument("task")
    power.add_argument("manifest", type=Path)
    power.add_argument("--pilot", type=Path)
    power.add_argument("assumptions", type=Path)
    power.add_argument(
        "--export", type=Path, help="write the report and any qualifying design to a new directory"
    )
    portfolio = sub.add_parser(
        "portfolio", help="compare fixed, greedy and multi-step pilot schedules"
    )
    portfolio.add_argument("project", type=Path)
    portfolio.add_argument("config", type=Path)
    portfolio.add_argument("--preview", action="store_true")
    cells = sub.add_parser("search-archive", help="freeze or reevaluate a completed search archive")
    cells.add_argument("project", type=Path)
    cells.add_argument("--definition", type=Path)
    cells.add_argument("--parent")
    cells.add_argument("--id")
    search = sub.add_parser("search", help="register a finite native search")
    search.add_argument("project", type=Path)
    search.add_argument("config", type=Path)
    search.add_argument("--preview", action="store_true")
    sequence = sub.add_parser("sequence", help="register a bounded pilot expansion")
    sequence.add_argument("project", type=Path)
    sequence.add_argument("config", type=Path)
    advance = sub.add_parser(
        "advance", help="review a completed cohort and queue the next if warranted"
    )
    advance.add_argument("project", type=Path)
    advance.add_argument("--export", type=Path)
    export = sub.add_parser("export", help="copy a study and pinned files into an offline history")
    export.add_argument("project", type=Path)
    export.add_argument("destination", type=Path)
    export.add_argument("--pin", action="append", type=Path, default=[])
    history = sub.add_parser("history", help="verify a portable study and read historical reports")
    history.add_argument("directory", type=Path)
    history.add_argument("task", nargs="?")
    history.add_argument("--expect")
    plan = sub.add_parser("plan")
    plan.add_argument("manifest", type=Path)
    plan.add_argument("--project", type=Path)
    for name, description in (
        ("create", "create an empty offline project"),
        ("open", "read project identity and source"),
        ("duplicate", "copy an idle project into a new directory"),
        ("rename", "change the display name"),
        ("archive", "mark archived without deleting data"),
        ("unarchive", "restore to active listings"),
    ):
        cmd = sub.add_parser(name, help=description)
        cmd.add_argument("project", type=Path)
        if name == "duplicate":
            cmd.add_argument("destination", type=Path)
        if name in ("create", "duplicate"):
            cmd.add_argument("--name")
        if name == "rename":
            cmd.add_argument("name")
    for name in (
        "submit",
        "inspect",
        "progress",
        "journal",
        "status",
        "storage",
        "run",
        "pause",
        "stop-search",
        "resume",
        "cancel",
        "retry",
        "report",
        "reindex",
    ):
        cmd = sub.add_parser(name)
        cmd.add_argument("project", type=Path)
        if name == "run":
            cmd.add_argument(
                "--interactive",
                action="store_true",
                help="pause native workers at their first boundary",
            )
        if name == "submit":
            cmd.add_argument("manifest", type=Path)
        if name in ("run", "resume"):
            cmd.add_argument("--limit", type=int)
        if name in ("cancel", "retry", "inspect", "progress"):
            cmd.add_argument("task")
        if name == "retry":
            cmd.add_argument("attempt")
    control = sub.add_parser("controls", help="inspect interactive workers or request a safe point")
    control.add_argument("project", type=Path)
    control.add_argument("--worker")
    control.add_argument("--revision", type=int)
    control.add_argument("--tick", type=int)
    control.add_argument("--action", dest="command", choices=["pause", "step", "pace", "resume"])
    control.add_argument("--request-id")
    from . import laws, portable

    portable.arguments(sub)

    laws.arguments(sub)
    gallery = sub.add_parser("gallery", help="browse and verify bundled starter projects")
    lessons = gallery.add_subparsers(dest="lesson", required=True)
    lessons.add_parser("list")
    create_card = lessons.add_parser("create")
    create_card.add_argument("slug")
    create_card.add_argument("directory", type=Path)
    lessons.add_parser("verify").add_argument("directory", type=Path)
    studio = sub.add_parser("studio", help="open the Qt desktop and attach to local projects")
    studio.add_argument("directory", nargs="?", type=Path)
    studio.add_argument("--library", type=Path, help="private Studio metadata directory")
    bridge = sub.add_parser("five-site", help="validate and display a pinned recording")
    bridge.add_argument("directory", type=Path)
    bridge.add_argument("--manifest-sha256", required=True)
    bridge.add_argument("--calibration-sha256", required=True)
    bridge.add_argument("--synthetic", action="store_true", help="accept only synthetic fixtures")
    bridge.add_argument("--sample", type=int, help="one zero-based sample per copy")
    learning = sub.add_parser("learning-062", help="audit V4-062 recorded learning scores")
    learning.add_argument("archive", type=Path)
    learning.add_argument("report", type=Path)
    learning.add_argument("--archive-sha256", required=True)
    learning.add_argument("--freeze-sha256", required=True)
    args = parser.parse_args()
    try:
        action = args.action
        if action == "studio":
            try:
                from .studio_window import launch
            except ImportError as exc:
                raise ValueError(
                    "Studio requires PySide6-Essentials on the active Python PATH"
                ) from exc
            return launch(args.bin, args.directory, args.library)
        code = 0
        if action == "learning-062":
            from engines.neural.learning_archive import inspect

            result = inspect(args.archive, args.report, args.archive_sha256, args.freeze_sha256)
        elif action == "five-site":
            from engines.neural.five_site import playback

            result = playback(
                args.directory, args.manifest_sha256, args.calibration_sha256,
                args.synthetic, args.sample
            )
        elif action == "laws":
            result = laws.execute(args)
        elif action == "template":
            result = portable.execute(args)
        elif action == "families":
            from . import families

            if args.run is not None or args.plan is not None:
                result = families.run(
                    args.bin,
                    args.run if args.plan is None else args.plan,
                    plan_only=args.plan is not None,
                    backend=args.backend,
                    workspace=args.workspace_bytes,
                    trace=args.trace_bytes,
                )
            elif args.backend != "cpu":
                parser.error("device selection requires --run or --plan")
            elif args.workspace_bytes is not None or args.trace_bytes is not None:
                parser.error("resource limits require --plan or --run")
            else:
                result = families.inventory()
            if args.quiet:
                return 0
        elif action == "mesh":
            from .mesh import run

            result = run(args.source, args.previous, args.bin, args.backend)
            code = int(result["failure"] is not None)
        elif action == "symbolic":
            from .symbolic import run

            result = run(args.source, args.previous, args.bin, args.backend)
            code = int(not result["normal"])
        elif action == "tokens":
            from engines.chemistry.token_device import Reservation
            from engines.chemistry.tokens import run

            reserve = None if args.backend == "cpu" else Reservation(args.bin, args.backend)
            result = run(args.source, args.previous, reserve)
        elif action == "curiosity":
            from discovery import curiosity

            if args.verify:
                from .plan import read, unique

                curiosity.verify(json.loads(read(args.verify), object_pairs_hook=unique))
                result = {"verified": True}
            else:
                result = curiosity.evaluate(args.bin.resolve() / "biosphere-rules")
        elif action == "compare-models":
            from science.measurements import projection

            if args.preview:
                result = projection.DESIGN
            elif args.verify:
                from .plan import read, unique

                projection.verify(
                    args.bin.resolve(), json.loads(read(args.verify), object_pairs_hook=unique)
                )
                result = {"verified": True, "timing": "recorded clocks reused"}
            else:
                result = projection.evaluate(args.bin.resolve())
        elif action == "causal-evidence":
            from . import causal_evidence
            from .plan import digest

            if args.preview:
                result = {
                    "design": causal_evidence.DESIGN,
                    "design_sha256": digest(causal_evidence.DESIGN),
                }
            elif args.verify:
                from .plan import read, unique

                causal_evidence.verify(json.loads(read(args.verify), object_pairs_hook=unique))
                result = {"verified": True}
            else:
                result = causal_evidence.evaluate(args.bin.resolve())
        elif action == "identity":
            from science.specimens import identity

            if args.verify:
                from .plan import read, unique

                identity.verify(json.loads(read(args.verify), object_pairs_hook=unique))
                result = {"verified": True}
            else:
                result = identity.evaluate(args.bin.resolve())
        elif action == "development":
            from engines.neural import development

            if args.verify:
                from .plan import read, unique

                development.verify(json.loads(read(args.verify), object_pairs_hook=unique))
                result = {"verified": True}
            else:
                result = development.evaluate(args.bin.resolve() / "biosphere-neural")
        elif action == "learning":
            from engines.neural import evaluation

            if args.verify:
                from .plan import read, unique

                evaluation.verify(json.loads(read(args.verify), object_pairs_hook=unique))
                result = {"verified": True}
            else:
                result = evaluation.evaluate(args.bin.resolve() / "biosphere-neural")
        elif action == "collective":
            from engines.coupled.collective import run

            result = run(args.source, args.verify)
        elif action == "ecology":
            from engines.coupled.ecology import run

            result = run(args.source, args.sample)
        elif action == "population":
            from engines.coupled.population import run

            result = run(args.source, args.previous)
        elif action == "selection":
            from engines.coupled.selection import run

            result = run(args.source, args.previous)
        elif action == "agents":
            from engines.coupled.agent_device import IntegerAllocator
            from engines.coupled.agents import run

            allocator = None if args.backend == "cpu" else IntegerAllocator(args.bin, args.backend)
            result = run(args.source, args.previous, allocator=allocator)
        elif action == "grant":
            result = research.issue(Project(args.project, args.bin), Path(args.policy))
        elif action == "revoke":
            result = research.revoke(Project(args.project, args.bin), args.grant)
        elif action == "research":
            result = research.receive(Project(args.project, args.bin))
        elif action == "controller":
            result = controller.execute(Project(args.project, args.bin), args)
        elif action == "regimes":
            from discovery.evaluator import evaluate

            from .plan import read, unique

            result = evaluate(json.loads(read(args.source), object_pairs_hook=unique))
        elif action == "dynamics":
            result = dynamics.execute(args)
        elif action == "innovation":
            result = innovation.execute(args)
        elif action == "information":
            result = information.execute(args)
        elif action == "gallery":
            from . import gallery

            if args.lesson == "list":
                result = gallery.cards()
            elif args.lesson == "create":
                result = gallery.create(args.bin, args.slug, args.directory)
            else:
                result = gallery.verify(args.bin, args.directory)
                code = int(not result["passed"])
        elif action == "chemistry":
            from .chemistry import execute

            result = execute(args)
        elif action == "combination":
            from .combination_panel import execute

            result = execute(args.export)
            code = int(not result["passed"])
        elif action == "autopsy":
            from .autopsy_panel import execute

            result = execute(args.export)
            code = int(not result["passed"])
        elif action == "assembler":
            from .assembler import execute

            result = execute(args)
            code = int(not result["passed"])
        elif action == "complexity":
            from .complexity import execute

            result = execute(args)
        elif action in ("record", "events"):
            from .recording import execute

            result = execute(args)
        elif action == "lineage":
            from .lineage import execute

            result = execute(args)
        elif action == "regulation":
            from .regulation import execute

            result = execute(args)
        elif action == "organization":
            from .organization import execute

            result = execute(args)
        elif action == "attribute":
            from .attribution import execute

            result = execute(args)
        elif action in ("trace", "slice", "correspond"):
            from .provenance import execute

            result = execute(args)
        elif action == "discover":
            from .extensions import discover as providers

            registry = providers(args.bin, args.paths)
            result = [
                info
                for info, _, _ in sorted(registry.values(), key=lambda row: row[0]["id"])
                if (not args.kind or info["kind"] == args.kind)
                and set(args.capability) <= set(info["capabilities"])
            ]
        elif action == "portfolio":
            from .portfolio import register

            result = register(Project(args.project, args.bin), args.config, args.preview)
        elif action == "search-archive":
            from .search_archive import archive

            result = archive(Project(args.project, args.bin), args.definition, args.parent, args.id)
        elif action == "search":
            from .search import register

            result = register(Project(args.project, args.bin), args.config, args.preview)
        elif action in ("sequence", "advance"):
            from .sequential import advance, register

            project = Project(args.project, args.bin)
            result = (
                register(project, args.config)
                if action == "sequence"
                else advance(project, args.export)
            )
        elif action == "calibrate":
            from .calibration import fit

            result = fit(Project(args.project, args.bin), args.tasks)
            if args.export:
                with args.export.open("x") as f:
                    json.dump(result, f, indent=2, sort_keys=True)
                    f.write("\n")
        elif action == "validate-power":
            from .calibration import score

            result = score(Project(args.project, args.bin), args.task)
        elif action == "power":
            from .power import optimize

            result = optimize(
                args.bin.resolve(), args.manifest, args.assumptions, args.export, args.pilot
            )
        elif action == "history":
            result = Project.history(args.directory, args.task, args.expect)
        elif action == "plan":
            result = (
                Project(args.project, args.bin).preview(args.manifest)
                if args.project
                else public_plan(compile_plan(args.manifest, args.bin.resolve()))
            )
        else:
            project = Project(args.project, args.bin)
            if action == "controls":
                from .controls import query

                result = query(project, args)
            elif action == "create":
                result = project.create(args.name)
            elif action == "open":
                result = project.open()
            elif action == "export":
                result = project.export(args.destination, args.pin)
            elif action == "duplicate":
                result = project.duplicate(args.destination, args.name)
            elif action == "rename":
                result = project.rename(args.name)
            elif action in ("archive", "unarchive"):
                result = project.archive(action == "archive")
            elif action == "submit":
                result = project.submit(args.manifest)
            elif action in ("run", "resume"):
                if args.limit is not None:
                    integer(args.limit)
                result = project.run(
                    args.limit, action == "resume", getattr(args, "interactive", False)
                )
                code = int(any(t["state"] != "completed" for t in result["tasks"].values()))
            elif action == "journal":
                result = project.journal()
            elif action == "progress":
                result = project.progress(args.task)
            elif action == "inspect":
                result = project.inspect(args.task)
            elif action == "storage":
                result = project.storage()
            elif action == "status":
                result = project.status()
            elif action in ("report", "reindex"):
                result = project.report(action == "reindex")
            else:
                result = project.control(
                    action, getattr(args, "task", None), getattr(args, "attempt", None)
                )
        print(json.dumps(result, indent=None if action in ("mesh", "symbolic") else 2))
        return code
    except (
        ValueError,
        IndexError,
        KeyError,
        TypeError,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as e:
        parser.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
