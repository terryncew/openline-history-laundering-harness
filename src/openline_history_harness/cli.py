from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evidence import verify_evidence_bundle
from .experiment import ExperimentConfig
from .pipeline import run_pipeline
from .schemas import GateFailureMode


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
        default=None,
        help=(
            "Receipt path. Defaults to "
            "<root>/receipts/experiment.jsonl."
        ),
    )
    verify.add_argument(
        "--anchor",
        default=None,
        help=(
            "Anchor path. Defaults to "
            "<root>/receipts/experiment.anchor.json."
        ),
    )
    verify.add_argument("--source-root", default=None)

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

    root = Path(args.root)
    receipt_path = (
        Path(args.receipts)
        if args.receipts is not None
        else Path("receipts/experiment.jsonl")
    )
    anchor_path = (
        Path(args.anchor)
        if args.anchor is not None
        else Path("receipts/experiment.anchor.json")
    )
    result = verify_evidence_bundle(
        root=root,
        receipt_path=receipt_path,
        anchor_path=anchor_path,
        source_root=args.source_root,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
