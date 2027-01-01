"""Command line interface. Network access is kept outside the installed tools."""

import argparse
import json
from dataclasses import replace
from math import isfinite
from pathlib import Path

from .authoring import ACTIONS, SUPPORTS, Tuning, generate
from .catalog import search
from .composition import compose
from .contacts import agreement, episodes
from .gait import gait
from .joining import checked_match, joined
from .kinematics import Limb, aim, plant, solve_two_bone
from .metrics import braking, human_features, infer_contacts, quality, seam, transition
from .model import load, load_rig, save
from .multiped import example
from .posture import rotate_window
from .recipe import parse as parse_plan
from .refine import refine
from .render import VIEWS, timed_board, video
from .rigging import mirror, normalize, retarget
from .study import compare
from .support import Support, stabilize
from .swing import smooth_swing
from .timeline import loop, match_overlap, retime, stride

Z_UP = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
DEMOS = {"quadruped": (2, "四脚・対角歩容の機構例"), "tripod": (3, "六脚・交互三脚の機構例")}


def _finite(value):
    result = float(value)
    if not isfinite(result):
        raise argparse.ArgumentTypeError("expected a finite value")
    return result


def _source(args, path):
    return load(path, scale=args.scale, basis=Z_UP if args.z_up else None)


def _output(obj, path=None):
    text = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    if path:
        Path(path).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def _supports(args):
    specs = []
    for names in args.stabilize or []:
        if len(names) < 4:
            raise ValueError("a leg needs BASE MID TIP MARKER [SOLE ...]")
        specs.append(Support(Limb(*names[:3]), names[3], tuple(names[4:])))
    return specs


def _masks(c, specs, floor):
    missing = [s.marker for s in specs if s.marker not in c.contacts]
    if missing:
        estimate = infer_contacts(c, missing, floor)
        c = c.edited(
            f"estimated floor contact {missing}",
            contacts={**c.contacts, **estimate.contacts},
            meta={**estimate.meta, "contacts": f"estimated {missing}, retained supplied masks"},
        )
    return c


def _edits(c, args):
    for joint, axis, degrees, start, peak, stop in args.rotate or []:
        c = rotate_window(c, joint, axis, float(degrees), int(start), int(peak), int(stop))
    if args.command == "edit" and args.crop:
        c = c.crop(*args.crop)
    if args.speed != 1 or args.ramp_in or args.ramp_out or args.hold or args.resample:
        c = retime(
            c,
            args.speed,
            fps=args.resample,
            ramp_in=args.ramp_in,
            ramp_out=args.ramp_out,
            hold=args.hold,
        )
    if args.stride != 1:
        c = stride(c, args.stride)
    if args.mirror:
        pairs = [
            (k, "Right" + k[4:])
            for k in c.rig.names
            if k.startswith("Left") and "Right" + k[4:] in c.rig.names
        ]
        c = mirror(c, pairs)
    if args.normalize:
        c = normalize(c, args.normalize, length=args.length)
    if args.loop:
        c = loop(c, args.loop)
    if args.aim:
        joint, *coords = args.aim
        c = aim(c, joint, [float(x) for x in coords], max_degrees=args.max_angle)
    for root, middle, tip, *coords in args.ik or []:
        c = solve_two_bone(c, Limb(root, middle, tip), [float(x) for x in coords])
    for root, middle, tip, marker in args.plant or []:
        if marker not in c.contacts:
            mask = infer_contacts(c, [marker], args.floor)
            c = replace(c, contacts={**c.contacts, **mask.contacts}, meta=mask.meta)
        c = plant(c, Limb(root, middle, tip), marker=marker, floor=args.floor)
    specs = _supports(args)
    if specs:
        c = stabilize(_masks(c, specs, args.floor), specs, floor=args.floor)
    return c


def _run(args):
    op = args.command
    if op == "search":
        result = {}
        if args.kind != "measured":
            result["procedural"] = [
                {"action": k, "label": v[1]}
                for k, v in {**ACTIONS, **DEMOS}.items()
                if all(q.casefold() in (k + " " + v[1]).casefold() for q in args.query)
            ]
        if args.kind != "procedural":
            result["measured"] = search(" ".join(args.query))
        return _output(result)
    if op == "plan":
        return _output(
            parse_plan(
                args.text, fps=args.fps, overlap_s="auto" if args.overlap is None else args.overlap
            ),
            args.output,
        )
    if op == "compose":
        paths = [Path(x) for x in (args.plan, args.output, args.audit) if x]
        for i, path in enumerate(paths):
            if any(
                path.resolve() == other.resolve()
                or (path.exists() and other.exists() and path.samefile(other))
                for other in paths[:i]
            ):
                raise ValueError("plan, motion output and audit need distinct paths")
        if args.plan:
            plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
        else:
            plan = parse_plan(args.text)
        c, audit = compose(plan, max_step_deg=args.max_step_deg)
        if args.require_clean and audit["warnings"]:
            _output(audit, args.audit)
            raise ValueError("composition has warnings, motion was not written")
    elif op == "generate":
        if args.action in DEMOS:
            if args.tuning:
                raise ValueError("tuning applies to the mannequin only")
            if args.stage != "final":
                raise ValueError("multiped demos have only a final stage")
            c = example(
                DEMOS[args.action][0],
                fps=args.fps,
                lags=args.leg_lags,
                duty=0.59 if args.duty is None else args.duty,
                cycles=3 if args.cycles is None else args.cycles,
            )
        else:
            if any(v is not None for v in (args.leg_lags, args.duty, args.cycles)):
                raise ValueError("--leg-lags, --cycles and --duty are for quadruped or tripod")
            tuning = Tuning(**json.loads(args.tuning)) if args.tuning else None
            c = generate(args.action, fps=args.fps, stage=args.stage, tuning=tuning)
    elif op in ("join", "render", "match"):
        clips = [_source(args, path) for path in args.inputs]
        if op == "render":
            views = tuple(VIEWS) if args.view == "all" else (args.view,)
            board = timed_board(clips, views, cell=tuple(args.cell), fps=args.fps, human=args.human)
            return video(board, args.output)
        if args.mannequin and args.stabilize:
            raise ValueError("choose either --mannequin or explicit --stabilize chains")
        specs = SUPPORTS if args.mannequin else _supports(args)
        if op == "match":
            if (specs or args.floor) and not args.checked:
                raise ValueError("stabilization and floor on match require --checked")
            matcher = checked_match if args.checked else match_overlap
            settings = {"supports": specs, "floor": args.floor} if args.checked else {}
            suggestion = matcher(
                *clips,
                args.overlap,
                head=args.max_head,
                tail=args.max_tail,
                yaw=args.yaw,
                joints=args.joints,
                **settings,
            )
            return _output(suggestion, args.output)
        if len(clips) < 2:
            raise ValueError("join takes at least two inputs")
        if args.trim_tail or args.skip_head:
            if len(clips) != 2 or min(args.trim_tail, args.skip_head) < 0:
                raise ValueError("explicit trims require two inputs and nonnegative frame counts")
            a, b = clips
            clips = [a.crop(0, len(a) - args.trim_tail), b.crop(args.skip_head, len(b))]
        c = _masks(clips[0], specs, args.floor)
        for other in clips[1:]:
            other = _masks(other, specs, args.floor)
            c = joined(c, other, args.overlap, yaw=args.yaw, floor=args.floor, supports=specs)
    else:
        if op == "inspect" and args.rig_only:
            rig = load_rig(args.input, scale=args.scale, basis=Z_UP if args.z_up else None)
            from .model import SPACE

            return _output(
                {"version": "motion-forge-rig/1", "space": SPACE, "rig": rig.to_dict()}, args.output
            )
        c = _source(args, args.input)
        if op == "inspect":
            return _output(
                dict(
                    frames=len(c),
                    fps=c.fps,
                    rig=c.rig.to_dict(),
                    contacts=list(c.contacts),
                    sources=c.sources,
                    meta=c.meta,
                ),
                args.output,
            )
        if op in ("refine", "swing"):
            if args.audit and Path(args.audit).resolve() in {
                Path(args.input).resolve(),
                Path(args.output).resolve(),
            }:
                raise ValueError("--audit must be a separate path")
            if Path(args.output).resolve() == Path(args.input).resolve():
                raise ValueError(f"{op} requires a new output path")
            if bool(args.mannequin) == bool(args.stabilize):
                option = "--leg" if op == "swing" else "--stabilize"
                raise ValueError(f"choose either --mannequin or explicit {option} chains")
            specs = SUPPORTS if args.mannequin else _supports(args)
            if op == "swing":
                c, audit = smooth_swing(c, specs, floor=args.floor, max_edit=args.max_edit)
            else:
                if args.estimate_missing:
                    c = _masks(c, specs, args.floor)
                c, audit = refine(
                    c, specs, floor=args.floor, max_growth=args.max_growth, max_edit=args.max_edit
                )
        if op == "report":
            reference = c
            if args.contact_rule is not None and not args.markers:
                raise ValueError("--contact-rule requires --markers")
            if args.markers:
                clearance, vertical, duration = args.contact_rule or (0.035, 0.3, 0.06)
                c = infer_contacts(
                    c,
                    args.markers,
                    args.floor,
                    clearance=clearance,
                    vertical_speed=vertical,
                    min_seconds=duration,
                )
            metrics = quality(c, floor=args.floor)
            if args.markers:
                metrics["contact_rule"] = c.meta["contact_rule"]
            if args.contact_events:
                metrics["contact_events"] = episodes(c, floor=args.floor)
                metrics["mask_agreement"] = None
                if args.markers and c.contacts.keys() <= reference.contacts.keys():
                    metrics["mask_agreement"] = agreement(reference, c)
            if args.human:
                metrics.update(human_features(c, args.floor))
            if args.study:
                metrics["study"] = compare(c, args.study, floor=args.floor)
            if args.braking:
                metrics["braking"] = braking(c)
            if bool(args.gait) != bool(args.period_range):
                raise ValueError("use --gait and --period-range together")
            if args.gait:
                metrics["gait"] = gait(c, args.gait, args.period_range)
            if args.seam:
                metrics["seams"] = {i: seam(c, i) for i in args.seam}
            if args.transition:
                metrics["transitions"] = [
                    transition(c, start, stop, floor=args.floor) for start, stop in args.transition
                ]
            metrics["sources"] = c.sources
            metrics["contact_method"] = c.meta.get(
                "contacts", "provided" if c.contacts else "unknown"
            )
            return _output(metrics, args.output)
        if op == "retarget":
            target = load_rig(
                args.target, scale=args.target_scale, basis=Z_UP if args.target_z_up else None
            )
            mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8"))
            if not isinstance(mapping, dict):
                raise ValueError("mapping must be a JSON object")
            c = retarget(c, target, mapping, scale=args.travel_scale)
    if op in ("edit", "generate"):
        c = _edits(c, args)
    save(
        c,
        args.output,
        scale=args.output_scale,
        order=args.order,
        basis=Z_UP if args.output_z_up else None,
    )
    if op in ("refine", "swing", "compose"):
        _output(audit, args.audit)


def parser():
    p = argparse.ArgumentParser(prog="motion-forge", description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("search", "search offline measured metadata and procedural scores"),
        ("inspect", "read the rig and provenance"),
        ("generate", "author a motion without any measured data"),
        ("plan", "parse short Japanese instructions or action IDs into a motion plan"),
        ("compose", "generate an ordered plan, compare crossfades, and audit the result"),
        ("convert", "convert BVH / Motion Forge JSON"),
        (
            "edit",
            "rotate, crop, retime, stride, reflect, normalize, loop, aim, solve and pin, in that order",
        ),
        ("refine", "compare six floor repairs and keep input if none meets the limits"),
        (
            "swing",
            "reduce sudden leg rotations on a JSON clip with annotated stances and audit the result",
        ),
        ("retarget", "transfer rest-relative rotations to a target clip's rig"),
        ("match", "suggest trims by pose, velocity and contact agreement"),
        ("join", "crossfade two or more clips on a common rig"),
        ("render", "silent MP4, one column per clip with synchronized views"),
        ("report", "kinematic metrics as JSON; missing contacts give nulls"),
    ]:
        s = commands.add_parser(name, help=help_text, description=help_text)
        if name == "search":
            s.add_argument("query", nargs="*")
            s.add_argument("--kind", choices=["all", "measured", "procedural"], default="all")
            continue
        if name == "plan":
            s.add_argument("text", help="Example: 歩いて止まる → 0.5秒静止 → 振り向く")
            s.add_argument("--fps", type=int, default=60)
            s.add_argument("--overlap", type=_finite, default=None, help="fixed overlap in seconds")
            s.add_argument("-o", "--output", help="write plan JSON, default stdout")
            continue
        if name == "compose":
            source = s.add_mutually_exclusive_group(required=True)
            source.add_argument("--plan", help="read a motion-forge-plan/1 JSON file")
            source.add_argument("--text", help="plan and compose with defaults in one step")
            s.add_argument("--audit", help="write decisions as JSON, default stdout")
            s.add_argument(
                "--max-step-deg",
                type=_finite,
                help="warn when any local joint rotation exceeds this many degrees in one frame",
            )
            s.add_argument(
                "--require-clean",
                action="store_true",
                help="emit the audit but skip motion output if there are warnings",
            )
        elif name == "generate":
            s.add_argument("action", choices=list(ACTIONS) + list(DEMOS))
            s.add_argument(
                "--leg-lags",
                type=_finite,
                nargs="+",
                metavar="TURNS",
                help="multiped lags relative to left front (0), left then right, front to rear",
            )
            s.add_argument("--cycles", type=int, help="multiped cycle count (1–100), default 3")
            s.add_argument("--duty", type=_finite, help="multiped contact fraction per cycle")
            s.add_argument("--stage", choices=["block", "pin", "final"], default="final")
            s.add_argument("--fps", type=_finite, default=60.0)
            s.add_argument(
                "--tuning", metavar="JSON", help="mannequin style overrides as a JSON object"
            )
        else:
            if name in ("render", "join", "match"):
                s.add_argument("inputs", nargs=2 if name == "match" else "+")
            else:
                s.add_argument("input")
            s.add_argument("--scale", type=_finite, default=1.0, help="metres per input BVH unit")
            s.add_argument("--z-up", action="store_true", help="input BVH is Z up, -Y forward")
        s.add_argument("-o", "--output", required=name not in ("report", "inspect", "match"))
        if name not in ("inspect", "report", "render", "match"):
            s.add_argument(
                "--output-scale", type=_finite, default=1.0, help="metres per output BVH unit"
            )
            s.add_argument("--output-z-up", action="store_true", help="write Z up, -Y forward BVH")
            s.add_argument("--order", default="ZXY", help="intrinsic BVH Euler order")
        if name == "edit":
            s.add_argument(
                "--crop",
                nargs=2,
                type=int,
                metavar=("START", "STOP"),
                help="keep samples [START, STOP) before editing",
            )
        if name in ("generate", "edit"):
            s.add_argument(
                "--rotate",
                nargs=6,
                action="append",
                metavar=("JOINT", "AXIS", "DEG", "START", "PEAK", "STOP"),
                help="temporary local X/Y/Z rotation on [START, STOP), before other edits; repeatable",
            )
            s.add_argument("--speed", type=_finite, default=1.0)
            s.add_argument("--resample", type=_finite, help="edited clip fps")
            s.add_argument("--ramp-in", type=_finite, default=0.0, help="fraction [0..1]")
            s.add_argument("--ramp-out", type=_finite, default=0.0, help="fraction [0..1]")
            s.add_argument("--hold", type=_finite, default=0.0, help="end hold in seconds")
            s.add_argument("--stride", type=_finite, default=1.0, help="horizontal root multiplier")
            s.add_argument(
                "--mirror", action="store_true", help="mirror X and swap Left/Right prefixes"
            )
            s.add_argument("--normalize", nargs="+", metavar="JOINT", help="ordered chain to scale")
            s.add_argument(
                "--length", type=_finite, default=1.0, help="target chain length in metres"
            )
            s.add_argument("--loop", type=_finite, help="loop overlap seconds")
            s.add_argument("--aim", nargs=4, metavar=("JOINT", "X", "Y", "Z"))
            s.add_argument("--max-angle", type=_finite, default=45.0, help="aim cap in degrees")
            s.add_argument(
                "--ik", nargs=6, action="append", metavar=("BASE", "MID", "TIP", "X", "Y", "Z")
            )
            s.add_argument(
                "--plant", nargs=4, action="append", metavar=("BASE", "MID", "TIP", "MARKER")
            )
        if name in ("refine", "swing"):
            s.add_argument("--mannequin", action="store_true", help="use both built-in leg chains")
            s.add_argument("--audit", help="write decisions as JSON, default stdout")
            s.add_argument(
                "--max-edit",
                type=_finite,
                help="max displacement of any joint in metres. Default scales with support error and leg length"
                if name == "refine"
                else "max displacement of any joint in metres. Default 2%% of shortest chain length",
            )
        if name == "swing":
            s.add_argument(
                "--leg",
                dest="stabilize",
                nargs="+",
                action="append",
                metavar="JOINT",
                help="BASE MID TIP MARKER [SOLE ...], repeat for every floor mask in the input JSON",
            )
        if name == "refine":
            s.add_argument(
                "--estimate-missing",
                action="store_true",
                help="estimate missing masks once before comparing",
            )
            s.add_argument(
                "--max-growth",
                type=_finite,
                default=0.05,
                help="fractional allowance on kinematic peaks",
            )
        if name in ("join", "match"):
            s.add_argument(
                "--mannequin", action="store_true", help="stabilize both built-in leg chains"
            )
        if name in ("edit", "generate", "join", "match", "refine"):
            s.add_argument(
                "--stabilize",
                nargs="+",
                action="append",
                metavar="JOINT",
                help="BASE MID TIP MARKER [SOLE ...], repeat for each leg. "
                "Solve all legs with root height adjustment. In refine, missing masks require --estimate-missing.",
            )
        if name in ("edit", "generate", "report", "join", "match", "refine", "swing"):
            s.add_argument("--floor", type=_finite, default=0.0)
        if name == "inspect":
            s.add_argument("--rig-only", action="store_true", help="read/write a standalone rig")
        if name == "retarget":
            s.add_argument("target")
            s.add_argument("mapping", help="JSON object from source names to target names")
            s.add_argument("--target-scale", type=_finite, default=1.0)
            s.add_argument("--target-z-up", action="store_true")
            s.add_argument("--travel-scale", type=_finite, default=1.0)
        if name == "match":
            s.add_argument(
                "--checked",
                action="store_true",
                help="compare the actual proposed join with the full join and report reasons",
            )
            s.add_argument(
                "--max-head", type=_finite, default=0.0, help="allowed B prefix trim in seconds"
            )
            s.add_argument(
                "--max-tail", type=_finite, default=0.0, help="allowed A suffix trim in seconds"
            )
            s.add_argument("--joints", nargs="+", help="restrict geometry to these joint names")
        if name == "join":
            s.add_argument("--skip-head", type=int, default=0, help="skip N samples at start of B")
            s.add_argument(
                "--trim-tail", type=int, default=0, help="remove N samples from end of A"
            )
        if name in ("join", "match"):
            s.add_argument("--overlap", type=_finite, default=0.3)
            s.add_argument(
                "--yaw", type=_finite, default=0.0, help="turn each incoming clip in radians"
            )
        if name in ("report", "render"):
            s.add_argument("--human", action="store_true", help="requires the study's joint naming")
        if name == "report":
            s.add_argument(
                "--study",
                choices=list(ACTIONS),
                help="compare to CMU study ranges with the common toe rule, requires human joint names",
            )
            s.add_argument(
                "--gait",
                nargs="+",
                metavar="TIP",
                help="body-frame gait timing relative to the first tip",
            )
            s.add_argument("--period-range", type=_finite, nargs=2, metavar=("MIN_S", "MAX_S"))
            s.add_argument(
                "--braking",
                action="store_true",
                help="human running and deceleration cues, not force measurements",
            )
            s.add_argument(
                "--markers", nargs="+", help="replace contacts with inferred marker masks"
            )
            s.add_argument(
                "--contact-events",
                action="store_true",
                help="include stance intervals and compare estimated masks to provided ones when available",
            )
            s.add_argument(
                "--contact-rule",
                type=_finite,
                nargs=3,
                metavar=("HEIGHT_M", "VERTICAL_M_S", "MIN_S"),
                help="estimator for --markers. Does not affect --study",
            )
            s.add_argument("--seam", type=int, nargs="+", help="first sample index after each seam")
            s.add_argument(
                "--transition",
                action="append",
                type=int,
                nargs=2,
                metavar=("START", "STOP"),
                help="half-open overlap indices with 0.1 s margin on each side",
            )
        if name == "render":
            s.add_argument(
                "--view",
                choices=["all", *VIEWS, "top"],
                default="all",
                help="all shows front, side and oblique. Use top for a plan view.",
            )
            s.add_argument("--fps", type=int, default=30)
            s.add_argument(
                "--cell", type=int, nargs=2, default=[640, 480], metavar=("WIDTH", "HEIGHT")
            )
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    try:
        _run(args)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
