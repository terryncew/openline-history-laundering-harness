from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from openline_history_harness.cli import main as cli_main
from openline_history_harness.evidence import (
    hash_file,
    verify_evidence_bundle,
)
from openline_history_harness.taphonomy import (
    TaphonomyConfig,
    accountability_dark_matter_ratio,
    chapman_estimate,
    run_taphonomy_experiment,
    run_taphonomy_pipeline,
)
from openline_receipts_core import (
    load_receipts,
    seal_chain,
    sha256_json,
)


def compact_config() -> TaphonomyConfig:
    return TaphonomyConfig(
        seeds=30,
        opportunities=800,
        systems=40,
    )


def reseal_forged_artifacts(
    output: Path,
    changed_paths: list[Path],
) -> None:
    manifest_path = output / "MANIFEST.json"
    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    changed_by_relative = {
        path.relative_to(output).as_posix(): path
        for path in changed_paths
    }
    for row in manifest["artifacts"]:
        changed = changed_by_relative.get(row["path"])
        if changed is not None:
            row["sha256"] = hash_file(changed)
            row["bytes"] = changed.stat().st_size
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    receipts_path = output / "receipts/experiment.jsonl"
    anchor_path = output / "receipts/experiment.anchor.json"
    rows = load_receipts(receipts_path)
    final = rows[-1]
    for relative, changed in changed_by_relative.items():
        final["artifact_hashes"][relative] = hash_file(changed)
    final["artifact_hashes"]["MANIFEST.json"] = hash_file(
        manifest_path
    )
    final["manifest_hash"] = hash_file(manifest_path)

    parent = None
    for row in rows:
        row["parent_hash"] = parent
        row["receipt_hash"] = sha256_json({
            key: value
            for key, value in row.items()
            if key != "receipt_hash"
        })
        parent = row["receipt_hash"]
    receipts_path.write_text(
        "".join(
            json.dumps(row, sort_keys=True) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    seal_chain(receipts_path, anchor_path)


def test_chapman_estimator_matches_definition():
    estimate = chapman_estimate(100, 80, 40)
    assert estimate == pytest.approx(((101 * 81) / 41) - 1)
    assert accountability_dark_matter_ratio(
        estimate,
        observed_union=140,
    ) == pytest.approx((estimate - 140) / estimate)


def test_invalid_overlap_is_rejected():
    with pytest.raises(ValueError):
        chapman_estimate(10, 8, 9)


def test_orthogonal_receipts_beat_correlated_records():
    result = run_taphonomy_experiment(compact_config())
    summary = result["scenario_summary"]
    orthogonal = summary["orthogonal_capture"]
    correlated = summary["correlated_capture"]

    assert result["falsifier"]["passed"] is True
    assert (
        orthogonal["mean_primary_population_relative_error"]
        < correlated["mean_primary_population_relative_error"]
    )
    assert (
        orthogonal["mean_primary_heldout_prediction_error_rate"]
        < correlated[
            "mean_primary_heldout_prediction_error_rate"
        ]
    )
    assert result["comparisons"]["marginal_capture_difference"] <= 0.05


def test_capture_comparison_uses_same_hidden_ground_truth():
    result = run_taphonomy_experiment(compact_config())
    rows = result["seed_metrics"]
    orthogonal = {
        row["seed"]: row["ground_truth_population"]
        for row in rows
        if row["scenario"] == "orthogonal_capture"
    }
    correlated = {
        row["seed"]: row["ground_truth_population"]
        for row in rows
        if row["scenario"] == "correlated_capture"
    }
    low_capture = {
        row["seed"]: row["ground_truth_population"]
        for row in rows
        if row["scenario"] == "orthogonal_low_capture"
    }
    assert orthogonal == correlated == low_capture


def test_capture_and_uptake_predictions_separate_cleanly():
    result = run_taphonomy_experiment(compact_config())
    summary = result["scenario_summary"]
    assert (
        summary["orthogonal_capture"][
            "mean_true_dark_matter_ratio_all"
        ]
        < summary["orthogonal_low_capture"][
            "mean_true_dark_matter_ratio_all"
        ]
    )
    assert (
        summary["orthogonal_enforced"][
            "mean_repeat_violation_rate"
        ]
        < summary["orthogonal_optional"][
            "mean_repeat_violation_rate"
        ]
    )
    assert abs(
        summary["orthogonal_enforced"][
            "mean_true_dark_matter_ratio_all"
        ]
        - summary["orthogonal_optional"][
            "mean_true_dark_matter_ratio_all"
        ]
    ) <= 0.03


def test_capture_and_correlation_sweeps_move_expected_endpoints():
    result = run_taphonomy_experiment(compact_config())
    rows = result["sensitivity_metrics"]
    capture = [
        row for row in rows if row["sweep"] == "capture_probability"
    ]
    correlation = [
        row
        for row in rows
        if row["sweep"] == "shared_failure_correlation"
    ]
    assert capture[0]["parameter"] == 0.35
    assert capture[-1]["parameter"] == 1.0
    assert (
        capture[0]["mean_true_dark_matter_ratio_all"]
        > capture[-1]["mean_true_dark_matter_ratio_all"]
    )
    assert (
        correlation[0]["mean_primary_population_relative_error"]
        < correlation[-1]["mean_primary_population_relative_error"]
    )
    assert (
        correlation[0][
            "mean_primary_heldout_prediction_error_rate"
        ]
        < correlation[-1][
            "mean_primary_heldout_prediction_error_rate"
        ]
    )


def test_simulated_marks_link_without_raw_event_identity():
    result = run_taphonomy_experiment(TaphonomyConfig(
        seeds=2,
        opportunities=300,
        systems=20,
    ))
    marks = result["sample_marks"]
    assert marks
    assert all("system_id" not in mark for mark in marks)
    assert all("event_key" not in mark for mark in marks)
    assert all(len(mark["link_token"]) == 64 for mark in marks)
    for mark in marks[:20]:
        expected = sha256_json({
            key: value
            for key, value in mark.items()
            if key != "mark_hash"
        })
        assert mark["mark_hash"] == expected

    token_witnesses = {}
    for mark in marks:
        token_witnesses.setdefault(
            mark["link_token"],
            set(),
        ).add(mark["witness_id"])
    assert any(len(value) > 1 for value in token_witnesses.values())


def test_taphonomy_pipeline_binds_outputs(tmp_path: Path):
    output = tmp_path / "taphonomy"
    result = run_taphonomy_pipeline(
        output,
        config=TaphonomyConfig(
            seeds=4,
            opportunities=250,
            systems=20,
        ),
    )
    assert result["evidence_verification"]["valid"] is True
    assert (output / "results/dashboard.html").exists()
    assert (output / "results/witness_marks.jsonl").exists()
    assert (output / "results/sensitivity.csv").exists()
    dashboard = (output / "results/dashboard.html").read_text(
        encoding="utf-8"
    )
    assert "Parameter sweeps" in dashboard
    assert "shared_failure_correlation" in dashboard

    manifest = json.loads(
        (output / "MANIFEST.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == "0.3.1"
    assert manifest["experiment"] == "causal_taphonomy"


def test_taphonomy_artifact_tamper_is_detected(tmp_path: Path):
    output = tmp_path / "taphonomy"
    run_taphonomy_pipeline(
        output,
        config=TaphonomyConfig(
            seeds=3,
            opportunities=220,
            systems=20,
        ),
    )
    summary = output / "results/summary.json"
    summary.write_text("{}\n", encoding="utf-8")
    verification = verify_evidence_bundle(
        root=output,
        receipt_path=output / "receipts/experiment.jsonl",
        anchor_path=output / "receipts/experiment.anchor.json",
    )
    assert verification["valid"] is False
    assert any(
        error["reason"] == "artifact_hash_mismatch"
        and error["path"] == "results/summary.json"
        for error in verification["evidence_errors"]
    )


def test_taphonomy_resealed_summary_forgery_is_caught(
    tmp_path: Path,
):
    repo = Path(__file__).resolve().parents[1]
    output = tmp_path / "taphonomy"
    run_taphonomy_pipeline(
        output,
        config=TaphonomyConfig(
            seeds=5,
            opportunities=300,
            systems=20,
        ),
        source_root=repo,
    )
    summary_path = output / "results/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["scenario_summary"]["orthogonal_capture"][
        "mean_primary_population_relative_error"
    ] = 0.000001
    summary_path.write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    reseal_forged_artifacts(output, [summary_path])

    verification = verify_evidence_bundle(
        root=output,
        receipt_path="receipts/experiment.jsonl",
        anchor_path="receipts/experiment.anchor.json",
        source_root=repo,
    )
    assert verification["chain"]["valid"] is True
    assert not any(
        error["reason"] == "artifact_hash_mismatch"
        for error in verification["evidence_errors"]
    )
    assert verification["valid"] is False
    assert any(
        error["reason"] == "taphonomy_summary_recompute_mismatch"
        for error in verification["evidence_errors"]
    )


def test_taphonomy_resealed_chapman_forgery_is_caught(
    tmp_path: Path,
):
    repo = Path(__file__).resolve().parents[1]
    output = tmp_path / "taphonomy"
    run_taphonomy_pipeline(
        output,
        config=TaphonomyConfig(
            seeds=5,
            opportunities=300,
            systems=20,
        ),
        source_root=repo,
    )
    pair_path = output / "results/pair_metrics.csv"
    with pair_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["chapman_estimate"] = "1.0"
    with pair_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    reseal_forged_artifacts(output, [pair_path])

    verification = verify_evidence_bundle(
        root=output,
        receipt_path="receipts/experiment.jsonl",
        anchor_path="receipts/experiment.anchor.json",
        source_root=repo,
    )
    assert verification["chain"]["valid"] is True
    assert not any(
        error["reason"] == "artifact_hash_mismatch"
        for error in verification["evidence_errors"]
    )
    assert verification["valid"] is False
    assert any(
        error["reason"] == "chapman_recompute_mismatch"
        for error in verification["evidence_errors"]
    )


def test_taphonomy_cli_runs_and_verifies(tmp_path: Path):
    output = tmp_path / "taphonomy"
    repo = Path(__file__).resolve().parents[1]
    returncode = cli_main([
        "run-taphonomy",
        "--seeds",
        "3",
        "--opportunities",
        "200",
        "--systems",
        "20",
        "--output-root",
        str(output),
        "--source-root",
        str(repo),
    ])
    assert returncode == 0
    returncode = cli_main([
        "verify-taphonomy",
        "--root",
        str(output),
        "--receipts",
        str(output / "receipts/experiment.jsonl"),
        "--anchor",
        str(output / "receipts/experiment.anchor.json"),
        "--source-root",
        str(repo),
    ])
    assert returncode == 0
