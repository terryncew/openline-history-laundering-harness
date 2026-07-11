from __future__ import annotations

import argparse
import json

from .core import seal_chain, verify_chain


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="openline-receipts",
    )
    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    verify = sub.add_parser("verify")
    verify.add_argument("receipt_path")
    verify.add_argument("--anchor")
    verify.add_argument(
        "--require-anchor",
        action="store_true",
    )

    seal = sub.add_parser("seal")
    seal.add_argument("receipt_path")
    seal.add_argument("anchor_path")

    args = parser.parse_args(argv)

    if args.command == "seal":
        payload = seal_chain(
            args.receipt_path,
            args.anchor_path,
        )
        print(json.dumps(payload, indent=2))
        return 0

    payload = verify_chain(
        args.receipt_path,
        args.anchor,
        require_anchor=args.require_anchor,
    )
    print(json.dumps(payload, indent=2))
    return 0 if payload["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
