from __future__ import annotations

import hashlib
import json
import time
import uuid
from json import JSONDecodeError
from pathlib import Path
from typing import Any, Dict, List, Optional


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def sha256_json(value: Any) -> str:
    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()


def load_receipts(path: str | Path) -> List[Dict[str, Any]]:
    receipt_path = Path(path)
    if not receipt_path.exists():
        return []

    rows: List[Dict[str, Any]] = []
    for line_number, line in enumerate(
        receipt_path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except JSONDecodeError as exc:
            raise ValueError(
                f"invalid JSON at line {line_number}: {exc.msg}"
            ) from exc
        if not isinstance(row, dict):
            raise ValueError(
                f"receipt at line {line_number} is not an object"
            )
        rows.append(row)
    return rows


def append_receipt(
    path: str | Path,
    payload: Dict[str, Any],
    *,
    schema: str = "openline.receipt.v0.1",
) -> Dict[str, Any]:
    receipt_path = Path(path)

    if receipt_path.exists():
        verification = verify_chain(receipt_path)
        if not verification["integrity_valid"]:
            raise ValueError(
                "cannot append to an invalid receipt chain"
            )
        parent_hash = verification["last_hash"]
    else:
        parent_hash = None

    receipt = {
        "schema": schema,
        "receipt_id": str(uuid.uuid4()),
        "timestamp": time.time(),
        "parent_hash": parent_hash,
        **payload,
    }
    receipt["receipt_hash"] = sha256_json({
        key: value
        for key, value in receipt.items()
        if key != "receipt_hash"
    })

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    with receipt_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                receipt,
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n"
        )
    return receipt


def _chain_digest(rows: List[Dict[str, Any]]) -> str:
    return sha256_json([
        row.get("receipt_hash")
        for row in rows
    ])


def _read_anchor(path: str | Path) -> tuple[Optional[dict], list[dict]]:
    anchor_path = Path(path)
    if not anchor_path.exists():
        return None, [{"reason": "missing_anchor_file"}]

    try:
        anchor = json.loads(
            anchor_path.read_text(encoding="utf-8")
        )
    except JSONDecodeError as exc:
        return None, [{
            "reason": "anchor_json_parse_error",
            "message": exc.msg,
        }]

    if not isinstance(anchor, dict):
        return None, [{"reason": "anchor_not_object"}]

    expected = sha256_json({
        key: value
        for key, value in anchor.items()
        if key != "anchor_hash"
    })
    if anchor.get("anchor_hash") != expected:
        return anchor, [{"reason": "anchor_hash_mismatch"}]

    return anchor, []


def verify_chain(
    receipt_path: str | Path,
    anchor_path: str | Path | None = None,
    *,
    require_anchor: bool = False,
) -> Dict[str, Any]:
    path = Path(receipt_path)

    if not path.exists():
        return {
            "path": str(path),
            "valid": False,
            "integrity_valid": False,
            "completeness_verified": False,
            "count": 0,
            "errors": [{"reason": "missing_receipt_file"}],
            "last_hash": None,
            "chain_digest": None,
            "anchor_status": "not_provided",
        }

    try:
        rows = load_receipts(path)
    except ValueError as exc:
        return {
            "path": str(path),
            "valid": False,
            "integrity_valid": False,
            "completeness_verified": False,
            "count": 0,
            "errors": [{
                "reason": "receipt_parse_error",
                "message": str(exc),
            }],
            "last_hash": None,
            "chain_digest": None,
            "anchor_status": "not_provided",
        }

    if not rows:
        return {
            "path": str(path),
            "valid": False,
            "integrity_valid": False,
            "completeness_verified": False,
            "count": 0,
            "errors": [{"reason": "empty_receipt_chain"}],
            "last_hash": None,
            "chain_digest": None,
            "anchor_status": "not_provided",
        }

    errors: List[Dict[str, Any]] = []
    previous = None

    for index, row in enumerate(rows):
        if row.get("parent_hash") != previous:
            errors.append({
                "index": index,
                "reason": "parent_hash_mismatch",
            })

        expected = sha256_json({
            key: value
            for key, value in row.items()
            if key != "receipt_hash"
        })
        if row.get("receipt_hash") != expected:
            errors.append({
                "index": index,
                "reason": "receipt_hash_mismatch",
            })

        previous = row.get("receipt_hash")

    integrity_valid = not errors
    completeness_verified = False
    anchor_status = "not_provided"
    anchor_errors: List[Dict[str, Any]] = []

    if anchor_path is not None:
        anchor, anchor_errors = _read_anchor(anchor_path)
        if anchor_errors:
            anchor_status = "invalid"
        elif integrity_valid and anchor is not None:
            checks = (
                (
                    anchor.get("expected_count") == len(rows),
                    "anchor_count_mismatch",
                ),
                (
                    anchor.get("expected_last_hash") == previous,
                    "anchor_last_hash_mismatch",
                ),
                (
                    anchor.get("chain_digest") == _chain_digest(rows),
                    "anchor_chain_digest_mismatch",
                ),
            )
            for passed, reason in checks:
                if not passed:
                    anchor_errors.append({"reason": reason})

            if anchor_errors:
                anchor_status = "mismatch"
            else:
                anchor_status = "verified"
                completeness_verified = True
    elif require_anchor:
        anchor_errors.append({
            "reason": "anchor_required_for_completeness"
        })
        anchor_status = "required_missing"

    all_errors = errors + anchor_errors
    return {
        "path": str(path),
        "valid": integrity_valid and not anchor_errors,
        "integrity_valid": integrity_valid,
        "completeness_verified": completeness_verified,
        "count": len(rows),
        "errors": all_errors,
        "last_hash": previous if integrity_valid else None,
        "chain_digest": (
            _chain_digest(rows)
            if integrity_valid
            else None
        ),
        "anchor_status": anchor_status,
    }


def seal_chain(
    receipt_path: str | Path,
    anchor_path: str | Path,
) -> Dict[str, Any]:
    verification = verify_chain(receipt_path)
    if not verification["integrity_valid"]:
        raise ValueError(
            "cannot seal a missing, empty, or invalid chain"
        )

    anchor = {
        "schema": "openline.receipt_anchor.v0.1",
        "anchor_id": str(uuid.uuid4()),
        "created_at": time.time(),
        "receipt_path": str(receipt_path),
        "expected_count": verification["count"],
        "expected_last_hash": verification["last_hash"],
        "chain_digest": verification["chain_digest"],
        "security_boundary": (
            "Unsigned local checkpoint. Completeness depends "
            "on retention outside the receipt writer's "
            "unilateral control."
        ),
    }
    anchor["anchor_hash"] = sha256_json(anchor)

    path = Path(anchor_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(anchor, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return anchor
