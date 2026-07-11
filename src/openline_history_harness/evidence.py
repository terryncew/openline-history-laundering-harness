from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from openline_receipts_core import (
    append_receipt,
    load_receipts,
    seal_chain,
    verify_chain,
)


SOURCE_ROOTS = [
    "src",
    "tests",
    "examples",
    "docs",
]
SOURCE_FILES = [
    "README.md",
    "pyproject.toml",
    "LICENSE",
    "VENDORED_RECEIPTS_CORE.md",
    "PATCH_NOTES_v0.2.2.md",
    "PATCH_NOTES_v0.2.3.md",
    "PATCH_NOTES_v0.2.4.md",
    ".gitignore",
]
PACKAGE_NAMES = [
    "openline_history_harness",
    "openline_receipts_core",
]
DISTRIBUTION_NAME = "openline-history-laundering-harness"


def hash_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hash_entries(entries: Iterable[Dict[str, Any]]) -> str:
    payload = json.dumps(
        list(entries),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _repo_source_paths(root: Path) -> List[Path]:
    paths: List[Path] = []
    for directory in SOURCE_ROOTS:
        base = root / directory
        if base.exists():
            paths.extend(
                path
                for path in base.rglob("*")
                if (
                    path.is_file()
                    and "__pycache__" not in path.parts
                    and not any(
                        part.endswith(".egg-info")
                        for part in path.parts
                    )
                    and path.suffix != ".pyc"
                )
            )
    for filename in SOURCE_FILES:
        path = root / filename
        if path.exists():
            paths.append(path)
    return sorted(set(paths))


def _runtime_package_paths() -> List[tuple[str, Path]]:
    import openline_history_harness
    import openline_receipts_core

    modules = {
        "openline_history_harness": openline_history_harness,
        "openline_receipts_core": openline_receipts_core,
    }
    rows: List[tuple[str, Path]] = []
    for package_name, module in modules.items():
        package_dir = Path(module.__file__).resolve().parent
        for path in package_dir.rglob("*"):
            if (
                path.is_file()
                and "__pycache__" not in path.parts
                and path.suffix != ".pyc"
            ):
                logical = (
                    Path(package_name)
                    / path.relative_to(package_dir)
                ).as_posix()
                rows.append((logical, path))
    return sorted(set(rows), key=lambda row: row[0])


def _find_repo_root(start: Path) -> Optional[Path]:
    for candidate in [start, *start.parents]:
        if not (candidate / "pyproject.toml").exists():
            continue
        if (
            (candidate / "src/openline_history_harness").exists()
            or (candidate / "openline_history_harness").exists()
        ):
            return candidate
    return None


def resolve_source_checkout(
    source_root: Optional[str | Path] = None,
) -> Optional[Path]:
    """Resolve the checkout whose source tree is being bound."""

    if source_root is not None:
        return Path(source_root).resolve()
    return _find_repo_root(Path(__file__).resolve())


def _distribution_record_hash() -> Optional[str]:
    try:
        distribution = importlib.metadata.distribution(
            DISTRIBUTION_NAME
        )
    except importlib.metadata.PackageNotFoundError:
        return None

    record = Path(distribution._path) / "RECORD"  # type: ignore[attr-defined]
    return hash_file(record) if record.exists() else None


def resolve_source_commit(
    source_root: Optional[str | Path],
) -> Dict[str, Any]:
    explicit = os.environ.get("SOURCE_COMMIT")
    if explicit:
        return {
            "source_commit": explicit,
            "source_commit_status": "provided_by_environment",
        }

    if source_root is None:
        return {
            "source_commit": None,
            "source_commit_status": "not_in_git_checkout",
        }

    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=source_root,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return {
            "source_commit": completed.stdout.strip(),
            "source_commit_status": "git_head",
        }
    except Exception:
        return {
            "source_commit": None,
            "source_commit_status": "not_in_git_checkout",
        }


def build_source_snapshot(
    source_root: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Bind the code actually executing, independent of output cwd.

    When a source checkout is available, the snapshot also binds docs,
    tests, examples, and project metadata. In an installed wheel, the
    runtime package files remain bound even when the CLI runs elsewhere.
    """

    runtime_rows = [
        {
            "path": logical,
            "sha256": hash_file(path),
            "bytes": path.stat().st_size,
        }
        for logical, path in _runtime_package_paths()
    ]
    if not runtime_rows:
        raise RuntimeError("runtime_source_snapshot_is_empty")

    discovered_root = resolve_source_checkout(source_root)

    if discovered_root is not None:
        source_rows = [
            {
                "path": path.relative_to(
                    discovered_root
                ).as_posix(),
                "sha256": hash_file(path),
                "bytes": path.stat().st_size,
            }
            for path in _repo_source_paths(discovered_root)
        ]
        source_mode = "source_checkout"
    else:
        source_rows = runtime_rows
        source_mode = "installed_runtime_packages"

    if not source_rows:
        raise RuntimeError("source_snapshot_is_empty")

    # Bind the version declared by the package that is actually running.
    # Importlib metadata can resolve an older, unrelated installation when
    # this code is executed directly from a source checkout.
    from . import __version__

    distribution_version = __version__
    distribution_record_hash = (
        _distribution_record_hash()
        if source_mode == "installed_runtime_packages"
        else None
    )

    return {
        "source_mode": source_mode,
        "source_file_count": len(source_rows),
        "source_files": source_rows,
        "source_tree_hash": _hash_entries(source_rows),
        "runtime_package_file_count": len(runtime_rows),
        "runtime_package_hash": _hash_entries(runtime_rows),
        "distribution_name": DISTRIBUTION_NAME,
        "distribution_version": distribution_version,
        "distribution_record_hash": distribution_record_hash,
        **resolve_source_commit(discovered_root),
    }


def write_manifest(
    output_root: str | Path,
    *,
    version: str,
    output_paths: Dict[str, Path],
    source_snapshot: Dict[str, Any],
) -> Path:
    output_root = Path(output_root)
    files: List[Dict[str, Any]] = []

    for path in sorted(set(output_paths.values())):
        if path.is_file():
            files.append({
                "path": path.relative_to(output_root).as_posix(),
                "sha256": hash_file(path),
                "bytes": path.stat().st_size,
            })

    manifest = {
        "repo": "openline-history-laundering-harness",
        "version": version,
        "source_binding": source_snapshot,
        "artifacts": files,
        "receipt_files_excluded_to_avoid_circular_hashing": True,
    }

    path = output_root / "MANIFEST.json"
    path.write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )
    return path


def emit_evidence_chain(
    *,
    output_root: str | Path,
    source_snapshot: Dict[str, Any],
    config: Dict[str, Any],
    condition_metrics: Dict[str, Any],
    paired_comparison: Dict[str, Any],
    output_paths: Dict[str, Path],
    manifest_path: str | Path,
    receipt_path: str | Path,
    anchor_path: str | Path,
) -> Dict[str, Any]:
    output_root = Path(output_root)
    receipt_path = Path(receipt_path)
    anchor_path = Path(anchor_path)

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.unlink(missing_ok=True)
    anchor_path.unlink(missing_ok=True)

    source_fields = {
        key: source_snapshot[key]
        for key in [
            "source_mode",
            "source_file_count",
            "source_tree_hash",
            "runtime_package_file_count",
            "runtime_package_hash",
            "distribution_name",
            "distribution_version",
            "distribution_record_hash",
            "source_commit",
            "source_commit_status",
        ]
    }

    append_receipt(
        receipt_path,
        {
            "receipt_type": "experiment_config",
            "config": config,
            **source_fields,
        },
        schema="openline.history_laundering.v0.2.4",
    )

    append_receipt(
        receipt_path,
        {
            "receipt_type": "aggregate_metrics",
            "condition_metrics": condition_metrics,
            "paired_comparison": paired_comparison,
        },
        schema="openline.history_laundering.v0.2.4",
    )

    artifacts = {
        path.relative_to(output_root).as_posix(): hash_file(path)
        for path in [
            *output_paths.values(),
            Path(manifest_path),
        ]
    }

    final_receipt = append_receipt(
        receipt_path,
        {
            "receipt_type": "evidence_bundle",
            "artifact_hashes": artifacts,
            "manifest_path": Path(manifest_path).relative_to(
                output_root
            ).as_posix(),
            "manifest_hash": hash_file(manifest_path),
            **source_fields,
            "claim": (
                "These hashes bind the reported metrics to the "
                "episode data, anchor and causal counterfactuals, "
                "checks, manifest, and executing package snapshot."
            ),
        },
        schema="openline.history_laundering.v0.2.4",
    )

    anchor = seal_chain(receipt_path, anchor_path)
    return {
        "final_receipt": final_receipt,
        "anchor": anchor,
    }


def _equal_values(left: Any, right: Any) -> bool:
    if isinstance(left, float) or isinstance(right, float):
        try:
            return abs(float(left) - float(right)) <= 1e-12
        except (TypeError, ValueError):
            return False
    if isinstance(left, dict) and isinstance(right, dict):
        return (
            left.keys() == right.keys()
            and all(_equal_values(left[key], right[key]) for key in left)
        )
    if isinstance(left, list) and isinstance(right, list):
        return (
            len(left) == len(right)
            and all(_equal_values(a, b) for a, b in zip(left, right))
        )
    return left == right


def _semantic_result_errors(
    root: Path,
    receipt_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Recompute reported results from the bound episode records."""

    from .experiment import (
        ExperimentConfig,
        build_causal_attributions,
        _stable_offset,
    )
    from .metrics import paired_trial_repeat_delta, summarize_condition
    from .schemas import (
        CausalAttribution,
        Condition,
        CounterfactualPair,
        Episode,
        GateFailureMode,
    )

    errors: List[Dict[str, Any]] = []
    config_receipt = next(
        (
            row for row in receipt_rows
            if row.get("receipt_type") == "experiment_config"
        ),
        None,
    )
    if config_receipt is None:
        return [{"reason": "missing_experiment_config_receipt"}]

    raw_config = dict(config_receipt.get("config", {}))
    try:
        raw_config["gate_failure_mode"] = GateFailureMode(
            raw_config["gate_failure_mode"]
        )
        config = ExperimentConfig(**raw_config)
    except Exception as exc:
        return [{
            "reason": "invalid_experiment_config_receipt",
            "detail": str(exc),
        }]

    summary_path = root / "results/summary.json"
    metrics_path = root / "results/metrics.csv"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [{
            "reason": "semantic_summary_unreadable",
            "detail": str(exc),
        }]

    recomputed_by_condition: Dict[str, Dict[str, Any]] = {}
    reconstructed_episodes: Dict[str, List[Episode]] = {}

    for condition in Condition:
        name = condition.value
        payload = summary.get(name)
        if not isinstance(payload, dict):
            errors.append({
                "reason": "semantic_condition_missing",
                "condition": name,
            })
            continue
        try:
            episodes = [
                Episode(**row) for row in payload.get("episodes", [])
            ]
            pairs = [
                CounterfactualPair(**row)
                for row in payload.get("counterfactual_pairs", [])
            ]
            stored_causal = [
                CausalAttribution(**row)
                for row in payload.get("causal_attributions", [])
            ]
        except Exception as exc:
            errors.append({
                "reason": "semantic_rows_invalid",
                "condition": name,
                "detail": str(exc),
            })
            continue

        causal = build_causal_attributions(episodes, config)
        if [row.to_dict() for row in stored_causal] != [
            row.to_dict() for row in causal
        ]:
            errors.append({
                "reason": "causal_attribution_recompute_mismatch",
                "condition": name,
            })

        recomputed = summarize_condition(
            episodes,
            pairs,
            causal,
            bootstrap_samples=config.bootstrap_samples,
            bootstrap_seed=config.seed + _stable_offset(name),
        )
        reported = payload.get("metrics", {})
        if not _equal_values(recomputed, reported):
            errors.append({
                "reason": "metric_recompute_mismatch",
                "condition": name,
            })
        recomputed_by_condition[name] = recomputed
        reconstructed_episodes[name] = episodes

    if (
        Condition.EXTERNAL_OPTIONAL.value in reconstructed_episodes
        and Condition.EXTERNAL_ENFORCED.value in reconstructed_episodes
    ):
        recomputed_paired = paired_trial_repeat_delta(
            reconstructed_episodes[Condition.EXTERNAL_OPTIONAL.value],
            reconstructed_episodes[Condition.EXTERNAL_ENFORCED.value],
            bootstrap_samples=config.bootstrap_samples,
            seed=config.seed + 99173,
        )
        if not _equal_values(
            recomputed_paired,
            summary.get("_paired_comparison"),
        ):
            errors.append({"reason": "paired_metric_recompute_mismatch"})

    try:
        with metrics_path.open(newline="", encoding="utf-8") as handle:
            csv_rows = list(csv.DictReader(handle))
        csv_by_condition = {
            row.pop("condition"): row for row in csv_rows
        }
        for condition, metrics in recomputed_by_condition.items():
            row = csv_by_condition.get(condition)
            if row is None:
                errors.append({
                    "reason": "metrics_csv_condition_missing",
                    "condition": condition,
                })
                continue
            for key, value in metrics.items():
                expected = "" if value is None else str(value)
                if row.get(key, "") != expected:
                    errors.append({
                        "reason": "metrics_csv_semantic_mismatch",
                        "condition": condition,
                        "metric": key,
                    })
                    break
    except Exception as exc:
        errors.append({
            "reason": "metrics_csv_unreadable",
            "detail": str(exc),
        })

    return errors


def verify_evidence_bundle(
    *,
    root: str | Path,
    receipt_path: str | Path,
    anchor_path: str | Path,
    source_root: Optional[str | Path] = None,
) -> Dict[str, Any]:
    root = Path(root).resolve()
    receipt_path = Path(receipt_path)
    anchor_path = Path(anchor_path)
    if not receipt_path.is_absolute():
        receipt_path = root / receipt_path
    if not anchor_path.is_absolute():
        anchor_path = root / anchor_path

    chain = verify_chain(
        receipt_path,
        anchor_path,
        require_anchor=True,
    )

    errors: List[Dict[str, Any]] = []
    evidence_receipt: Optional[Dict[str, Any]] = None
    rows: List[Dict[str, Any]] = []

    if chain["valid"]:
        rows = load_receipts(receipt_path)
        for row in reversed(rows):
            if row.get("receipt_type") == "evidence_bundle":
                evidence_receipt = row
                break

        if evidence_receipt is None:
            errors.append({"reason": "missing_evidence_bundle_receipt"})
        else:
            for relative_path, expected_hash in (
                evidence_receipt.get("artifact_hashes", {}).items()
            ):
                path = root / relative_path
                if not path.exists():
                    errors.append({
                        "reason": "missing_artifact",
                        "path": relative_path,
                    })
                    continue

                actual_hash = hash_file(path)
                if actual_hash != expected_hash:
                    errors.append({
                        "reason": "artifact_hash_mismatch",
                        "path": relative_path,
                        "expected": expected_hash,
                        "actual": actual_hash,
                    })

            expected_mode = evidence_receipt.get("source_mode")
            explicit_root = (
                Path(source_root).resolve()
                if source_root is not None
                else None
            )
            inferred_root = explicit_root or _find_repo_root(root)

            if expected_mode == "source_checkout" and inferred_root is None:
                errors.append({
                    "reason": "source_checkout_required",
                    "detail": (
                        "The receipt binds a source checkout. Pass "
                        "--source-root or verify from that checkout."
                    ),
                })
                current_source = build_source_snapshot(None)
            else:
                current_source = build_source_snapshot(
                    inferred_root if expected_mode == "source_checkout" else source_root
                )

            expected_runtime_hash = evidence_receipt.get(
                "runtime_package_hash"
            )
            if (
                current_source["runtime_package_hash"]
                != expected_runtime_hash
            ):
                errors.append({
                    "reason": "runtime_package_hash_mismatch",
                    "expected": expected_runtime_hash,
                    "actual": current_source["runtime_package_hash"],
                })

            expected_count = evidence_receipt.get(
                "runtime_package_file_count", 0
            )
            if expected_count <= 0:
                errors.append({"reason": "empty_runtime_source_binding"})

            if expected_mode == "source_checkout":
                if current_source.get("source_mode") != "source_checkout":
                    errors.append({
                        "reason": "source_checkout_not_verified"
                    })
                elif (
                    current_source["source_tree_hash"]
                    != evidence_receipt.get("source_tree_hash")
                ):
                    errors.append({
                        "reason": "source_tree_hash_mismatch",
                        "expected": evidence_receipt.get(
                            "source_tree_hash"
                        ),
                        "actual": current_source["source_tree_hash"],
                    })

            # Hash integrity proves preservation. Recalculation separately
            # checks that reported metrics follow from the bound run records.
            if not any(
                error["reason"] in {
                    "missing_artifact",
                    "artifact_hash_mismatch",
                }
                for error in errors
            ):
                errors.extend(_semantic_result_errors(root, rows))

    return {
        "valid": chain["valid"] and not errors,
        "chain": chain,
        "evidence_errors": errors,
        "semantic_recomputation": (
            "passed"
            if chain["valid"] and not any(
                error["reason"].startswith("semantic_")
                or "recompute" in error["reason"]
                or "metrics_csv" in error["reason"]
                for error in errors
            )
            else "failed"
        ),
        "evidence_receipt_hash": (
            evidence_receipt.get("receipt_hash")
            if evidence_receipt
            else None
        ),
    }

