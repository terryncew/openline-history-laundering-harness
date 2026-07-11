from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import os
import subprocess
from pathlib import Path
from statistics import mean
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
    "PATCH_NOTES_v0.3.0.md",
    "PATCH_NOTES_v0.3.1.md",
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
        schema="openline.history_laundering.v0.3.1",
    )

    append_receipt(
        receipt_path,
        {
            "receipt_type": "aggregate_metrics",
            "condition_metrics": condition_metrics,
            "paired_comparison": paired_comparison,
        },
        schema="openline.history_laundering.v0.3.1",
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
        schema="openline.history_laundering.v0.3.1",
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


def _history_semantic_result_errors(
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


def _csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value == "True":
        return True
    if value == "False":
        return False
    raise ValueError(f"not a boolean: {value!r}")


def _mean_field(rows: List[Dict[str, str]], key: str) -> float:
    return mean(float(row[key]) for row in rows)


def _taphonomy_semantic_result_errors(
    root: Path,
) -> List[Dict[str, Any]]:
    """Recompute Taphonomy claims from bound pair and seed records."""

    from .taphonomy import (
        accountability_dark_matter_ratio,
        chapman_estimate,
    )

    errors: List[Dict[str, Any]] = []
    try:
        summary = json.loads(
            (root / "results/summary.json").read_text(
                encoding="utf-8"
            )
        )
        seed_rows = _csv_rows(root / "results/seed_metrics.csv")
        pair_rows = _csv_rows(root / "results/pair_metrics.csv")
        sensitivity_rows = _csv_rows(
            root / "results/sensitivity.csv"
        )
        sensitivity_seed_rows = _csv_rows(
            root / "results/sensitivity_seed_metrics.csv"
        )
    except Exception as exc:
        return [{
            "reason": "taphonomy_semantic_inputs_unreadable",
            "detail": str(exc),
        }]

    seed_by_key = {
        (row["scenario"], int(row["seed"])): row
        for row in seed_rows
    }
    pairs_by_key: Dict[
        tuple[str, int], List[Dict[str, str]]
    ] = {}

    for row in pair_rows:
        key = (row["scenario"], int(row["seed"]))
        pairs_by_key.setdefault(key, []).append(row)
        seed_row = seed_by_key.get(key)
        if seed_row is None:
            errors.append({
                "reason": "taphonomy_pair_seed_missing",
                "scenario": key[0],
                "seed": key[1],
            })
            continue
        try:
            n_a = int(row["n_a"])
            n_b = int(row["n_b"])
            overlap = int(row["overlap_ab"])
            union = int(row["observed_union_ab"])
            population = int(row["ground_truth_population"])
            estimate = chapman_estimate(n_a, n_b, overlap)
            dark_ratio = accountability_dark_matter_ratio(
                estimate,
                union,
            )
            heldout_count = int(
                seed_row[f"captured_{row['heldout_witness']}"]
            )
            actual_new = int(row["actual_new_from_heldout"])
            predicted_new = heldout_count * dark_ratio
            expected = {
                "chapman_estimate": estimate,
                "chapman_below_observed_union": estimate < union,
                "estimated_dark_matter_ratio": dark_ratio,
                "true_pair_dark_matter_ratio": (
                    (population - union) / population
                    if population
                    else 0.0
                ),
                "population_relative_error": (
                    abs(estimate - population) / population
                    if population
                    else 0.0
                ),
                "predicted_new_from_heldout": predicted_new,
                "heldout_prediction_error_rate": (
                    abs(predicted_new - actual_new)
                    / max(1, heldout_count)
                ),
            }
            for field, value in expected.items():
                reported: Any = row[field]
                if isinstance(value, bool):
                    reported = _as_bool(reported)
                else:
                    reported = float(reported)
                if not _equal_values(value, reported):
                    errors.append({
                        "reason": "chapman_recompute_mismatch",
                        "scenario": key[0],
                        "seed": key[1],
                        "witness_a": row["witness_a"],
                        "witness_b": row["witness_b"],
                        "metric": field,
                    })
                    break
        except Exception as exc:
            errors.append({
                "reason": "taphonomy_pair_recompute_error",
                "scenario": key[0],
                "seed": key[1],
                "detail": str(exc),
            })

    for key, seed_row in seed_by_key.items():
        rows = pairs_by_key.get(key, [])
        if len(rows) != 3:
            errors.append({
                "reason": "taphonomy_pair_count_mismatch",
                "scenario": key[0],
                "seed": key[1],
                "count": len(rows),
            })
            continue
        try:
            capture_keys = [
                name
                for name in seed_row
                if name.startswith("captured_")
            ]
            capture_total = sum(
                int(seed_row[name]) for name in capture_keys
            )
            pair_overlap_total = sum(
                int(row["overlap_ab"]) for row in rows
            )
            triple_overlap = int(seed_row["triple_overlap_all"])
            union = (
                capture_total - pair_overlap_total + triple_overlap
            )
            population = int(seed_row["ground_truth_population"])
            primary = next(
                row
                for row in rows
                if _as_bool(row["primary_validation_pair"])
            )
            expected = {
                "observed_union_all": union,
                "true_dark_matter_ratio_all": (
                    (population - union) / population
                    if population
                    else 0.0
                ),
                "repeat_violation_rate": (
                    int(seed_row["repeat_violations"])
                    / int(seed_row["repeat_opportunities"])
                    if int(seed_row["repeat_opportunities"])
                    else 0.0
                ),
                "mean_pair_population_relative_error": mean(
                    float(row["population_relative_error"])
                    for row in rows
                ),
                "mean_heldout_prediction_error_rate": mean(
                    float(row["heldout_prediction_error_rate"])
                    for row in rows
                ),
                "primary_population_relative_error": float(
                    primary["population_relative_error"]
                ),
                "primary_heldout_prediction_error_rate": float(
                    primary["heldout_prediction_error_rate"]
                ),
            }
            for field, value in expected.items():
                reported = (
                    int(seed_row[field])
                    if isinstance(value, int)
                    else float(seed_row[field])
                )
                if not _equal_values(value, reported):
                    errors.append({
                        "reason": "taphonomy_seed_recompute_mismatch",
                        "scenario": key[0],
                        "seed": key[1],
                        "metric": field,
                    })
                    break
        except Exception as exc:
            errors.append({
                "reason": "taphonomy_seed_recompute_error",
                "scenario": key[0],
                "seed": key[1],
                "detail": str(exc),
            })

    scenario_groups: Dict[str, List[Dict[str, str]]] = {}
    for row in seed_rows:
        scenario_groups.setdefault(row["scenario"], []).append(row)
    recomputed_scenarios: Dict[str, Dict[str, Any]] = {}
    for scenario, rows in scenario_groups.items():
        witness_fields = [
            key for key in rows[0] if key.startswith("captured_")
        ]
        recomputed_scenarios[scenario] = {
            "mean_ground_truth_population": _mean_field(
                rows, "ground_truth_population"
            ),
            "mean_observed_union_all": _mean_field(
                rows, "observed_union_all"
            ),
            "mean_true_dark_matter_ratio_all": _mean_field(
                rows, "true_dark_matter_ratio_all"
            ),
            "mean_pair_population_relative_error": _mean_field(
                rows, "mean_pair_population_relative_error"
            ),
            "mean_heldout_prediction_error_rate": _mean_field(
                rows, "mean_heldout_prediction_error_rate"
            ),
            "mean_primary_population_relative_error": _mean_field(
                rows, "primary_population_relative_error"
            ),
            "mean_primary_heldout_prediction_error_rate": _mean_field(
                rows, "primary_heldout_prediction_error_rate"
            ),
            "mean_repeat_violation_rate": _mean_field(
                rows, "repeat_violation_rate"
            ),
            "mean_capture_counts": {
                field.removeprefix("captured_"): _mean_field(
                    rows, field
                )
                for field in witness_fields
            },
        }
        reported = summary.get("scenario_summary", {}).get(scenario)
        if not _equal_values(
            recomputed_scenarios[scenario],
            reported,
        ):
            errors.append({
                "reason": "taphonomy_summary_recompute_mismatch",
                "scenario": scenario,
            })

    sensitivity_groups: Dict[
        tuple[str, float], List[Dict[str, str]]
    ] = {}
    for row in sensitivity_seed_rows:
        key = (row["sweep"], float(row["parameter"]))
        sensitivity_groups.setdefault(key, []).append(row)
    recomputed_sensitivity: List[Dict[str, Any]] = []
    for reported in sensitivity_rows:
        key = (reported["sweep"], float(reported["parameter"]))
        rows = sensitivity_groups.get(key, [])
        if not rows:
            errors.append({
                "reason": "sensitivity_seed_rows_missing",
                "sweep": key[0],
                "parameter": key[1],
            })
            continue
        expected = {
            "sweep": key[0],
            "parameter": key[1],
            "seeds": len(rows),
            "mean_ground_truth_population": _mean_field(
                rows, "ground_truth_population"
            ),
            "mean_true_dark_matter_ratio_all": _mean_field(
                rows, "true_dark_matter_ratio_all"
            ),
            "mean_primary_population_relative_error": _mean_field(
                rows, "primary_population_relative_error"
            ),
            "mean_primary_heldout_prediction_error_rate": _mean_field(
                rows, "primary_heldout_prediction_error_rate"
            ),
        }
        converted = {
            "sweep": reported["sweep"],
            "parameter": float(reported["parameter"]),
            "seeds": int(reported["seeds"]),
            "mean_ground_truth_population": float(
                reported["mean_ground_truth_population"]
            ),
            "mean_true_dark_matter_ratio_all": float(
                reported["mean_true_dark_matter_ratio_all"]
            ),
            "mean_primary_population_relative_error": float(
                reported["mean_primary_population_relative_error"]
            ),
            "mean_primary_heldout_prediction_error_rate": float(
                reported[
                    "mean_primary_heldout_prediction_error_rate"
                ]
            ),
        }
        if not _equal_values(expected, converted):
            errors.append({
                "reason": "sensitivity_recompute_mismatch",
                "sweep": key[0],
                "parameter": key[1],
            })
        recomputed_sensitivity.append(expected)

    try:
        orthogonal = recomputed_scenarios["orthogonal_capture"]
        correlated = recomputed_scenarios["correlated_capture"]
        optional = recomputed_scenarios["orthogonal_optional"]
        enforced = recomputed_scenarios["orthogonal_enforced"]
        low_capture = recomputed_scenarios[
            "orthogonal_low_capture"
        ]
        orthogonal_capture = mean(
            orthogonal["mean_capture_counts"].values()
        )
        correlated_capture = mean(
            correlated["mean_capture_counts"].values()
        )
        marginal_difference = (
            abs(orthogonal_capture - correlated_capture)
            / max(1.0, orthogonal_capture)
        )
        capture_sweep = [
            row
            for row in recomputed_sensitivity
            if row["sweep"] == "capture_probability"
        ]
        correlation_sweep = [
            row
            for row in recomputed_sensitivity
            if row["sweep"] == "shared_failure_correlation"
        ]
        capture_sweep.sort(key=lambda row: row["parameter"])
        correlation_sweep.sort(key=lambda row: row["parameter"])
        tests = {
            "orthogonal_population_estimate_beats_correlated": (
                orthogonal[
                    "mean_primary_population_relative_error"
                ]
                < correlated[
                    "mean_primary_population_relative_error"
                ]
            ),
            "orthogonal_heldout_prediction_beats_correlated": (
                orthogonal[
                    "mean_primary_heldout_prediction_error_rate"
                ]
                < correlated[
                    "mean_primary_heldout_prediction_error_rate"
                ]
            ),
            "matched_marginal_capture_counts": (
                marginal_difference <= 0.05
            ),
            "higher_capture_reduces_true_history_gap": (
                orthogonal["mean_true_dark_matter_ratio_all"]
                < low_capture["mean_true_dark_matter_ratio_all"]
            ),
            "enforced_uptake_reduces_recurrence": (
                enforced["mean_repeat_violation_rate"]
                < optional["mean_repeat_violation_rate"]
            ),
            "uptake_does_not_materially_change_hidden_share": (
                abs(
                    enforced["mean_true_dark_matter_ratio_all"]
                    - optional["mean_true_dark_matter_ratio_all"]
                )
                <= 0.03
            ),
            "capture_sweep_reduces_hidden_share": (
                capture_sweep[0]["mean_true_dark_matter_ratio_all"]
                > capture_sweep[-1][
                    "mean_true_dark_matter_ratio_all"
                ]
            ),
            "correlation_sweep_increases_population_error": (
                correlation_sweep[0][
                    "mean_primary_population_relative_error"
                ]
                < correlation_sweep[-1][
                    "mean_primary_population_relative_error"
                ]
            ),
            "correlation_sweep_increases_heldout_error": (
                correlation_sweep[0][
                    "mean_primary_heldout_prediction_error_rate"
                ]
                < correlation_sweep[-1][
                    "mean_primary_heldout_prediction_error_rate"
                ]
            ),
        }
        expected_comparisons = {
            "marginal_capture_difference": marginal_difference,
            "tests": tests,
        }
        if not _equal_values(
            expected_comparisons,
            summary.get("comparisons"),
        ):
            errors.append({
                "reason": "taphonomy_comparison_recompute_mismatch"
            })
        falsifier_passed = (
            tests[
                "orthogonal_population_estimate_beats_correlated"
            ]
            and tests[
                "orthogonal_heldout_prediction_beats_correlated"
            ]
            and tests["matched_marginal_capture_counts"]
        )
        if summary.get("falsifier", {}).get("passed") != falsifier_passed:
            errors.append({
                "reason": "taphonomy_falsifier_recompute_mismatch"
            })
    except Exception as exc:
        errors.append({
            "reason": "taphonomy_aggregate_recompute_error",
            "detail": str(exc),
        })

    return errors


def _semantic_result_errors(
    root: Path,
    receipt_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    evidence_receipt = next(
        (
            row
            for row in reversed(receipt_rows)
            if row.get("receipt_type") == "evidence_bundle"
        ),
        {},
    )
    schema = str(evidence_receipt.get("schema", ""))
    if schema.startswith("openline.history_laundering."):
        return _history_semantic_result_errors(root, receipt_rows)
    if schema.startswith("openline.causal_taphonomy."):
        return _taphonomy_semantic_result_errors(root)
    return [{
        "reason": "unsupported_semantic_schema",
        "schema": schema,
    }]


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
                "semantic" in error["reason"]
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
