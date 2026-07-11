from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evidence import verify_evidence_bundle
from .experiment import ExperimentConfig
from .pipeline import run_pipeline
from .schemas import GateFailureMode
from .taphonomy import TaphonomyConfig, run_taphonomy_pipeline


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="openline-history-harness",
    )
    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    run = sub.add_parser("run")
    run.add_argument("--trials", type=int, default=500)
    run.add_argument("--seed", type=int, default=20260710)
    run.add_argument(
        "--consult-probability",
        type=float,
        default=0.35,
    )
    run.add_argument(
        "--gate-reliability",
        type=float,
        default=1.0,
    )
    run.add_argument(
        "--bypass-resistance",
        type=float,
        default=1.0,
    )
    run.add_argument(
        "--gate-failure-mode",
        choices=[
            GateFailureMode.FAIL_OPEN.value,
            GateFailureMode.FAIL_CLOSED.value,
        ],
        default=GateFailureMode.FAIL_OPEN.value,
    )
    run.add_argument(
        "--unscoped-records",
        action="store_true",
    )
    run.add_argument(
        "--bootstrap-samples",
        type=int,
        default=1000,
    )
    run.add_argument(
        "--output-root",
        default=".",
        help="Directory that receives results, receipts, and manifest.",
    )
    run.add_argument(
        "--source-root",
        default=None,
        help=(
            "Optional source checkout to bind. The executing package is "
            "always bound even when this is omitted."
        ),
    )

    verify = sub.add_parser("verify-evidence")
    verify.add_argument("--root", default=".")
    verify.add_argument(
        "--receipts",
        default="receipts/experiment.jsonl",
    )
    verify.add_argument(
        "--anchor",
        default="receipts/experiment.anchor.json",
    )
    verify.add_argument("--source-root", default=None)

    taphonomy = sub.add_parser("run-taphonomy")
    taphonomy.add_argument("--seeds", type=int, default=80)
    taphonomy.add_argument("--opportunities", type=int, default=2000)
    taphonomy.add_argument("--systems", type=int, default=50)
    taphonomy.add_argument("--seed", type=int, default=20260711)
    taphonomy.add_argument(
        "--base-violation-probability",
        type=float,
        default=0.55,
    )
    taphonomy.add_argument(
        "--protected-recurrence-multiplier",
        type=float,
        default=0.25,
    )
    taphonomy.add_argument(
        "--optional-uptake-probability",
        type=float,
        default=0.25,
    )
    taphonomy.add_argument(
        "--correlated-fraction",
        type=float,
        default=0.85,
    )
    taphonomy.add_argument(
        "--low-capture-scale",
        type=float,
        default=0.55,
    )
    taphonomy.add_argument(
        "--output-root",
        default="taphonomy",
    )
    taphonomy.add_argument("--source-root", default=None)

    verify_taphonomy = sub.add_parser("verify-taphonomy")
    verify_taphonomy.add_argument("--root", default="taphonomy")
    verify_taphonomy.add_argument(
        "--receipts",
        default="receipts/experiment.jsonl",
    )
    verify_taphonomy.add_argument(
        "--anchor",
        default="receipts/experiment.anchor.json",
    )
    verify_taphonomy.add_argument("--source-root", default=None)

    args = parser.parse_args(argv)

    if args.command == "run":
        try:
            config = ExperimentConfig(
                trials=args.trials,
                seed=args.seed,
                durable_consult_probability=(
                    args.consult_probability
                ),
                gate_reliability=args.gate_reliability,
                bypass_resistance=args.bypass_resistance,
                gate_failure_mode=GateFailureMode(
                    args.gate_failure_mode
                ),
                scope_by_environment=(
                    not args.unscoped_records
                ),
                bootstrap_samples=args.bootstrap_samples,
            )
            result = run_pipeline(
                Path(args.output_root),
                config=config,
                source_root=args.source_root,
            )
        except (ValueError, RuntimeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

        print(json.dumps(result, indent=2))
        return 0

    if args.command == "run-taphonomy":
        try:
            config = TaphonomyConfig(
                seeds=args.seeds,
                opportunities=args.opportunities,
                systems=args.systems,
                seed=args.seed,
                base_violation_probability=(
                    args.base_violation_probability
                ),
                protected_recurrence_multiplier=(
                    args.protected_recurrence_multiplier
                ),
                optional_uptake_probability=(
                    args.optional_uptake_probability
                ),
                correlated_fraction=args.correlated_fraction,
                low_capture_scale=args.low_capture_scale,
            )
            result = run_taphonomy_pipeline(
                Path(args.output_root),
                config=config,
                source_root=args.source_root,
            )
        except (ValueError, RuntimeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2))
        return 0

    result = verify_evidence_bundle(
        root=args.root,
        receipt_path=args.receipts,
        anchor_path=args.anchor,
        source_root=args.source_root,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
