from __future__ import annotations

import json
import shutil
from pathlib import Path

from openline_receipts_core import (
    load_receipts,
    seal_chain,
    sha256_json,
    verify_chain,
)

from openline_history_harness.cli import main as cli_main
from openline_history_harness.evidence import (
    build_source_snapshot,
    hash_file,
    verify_evidence_bundle,
)
from openline_history_harness.experiment import (
    ExperimentConfig,
    run_condition,
    run_experiment,
    run_mechanism_sanity_checks,
)
from openline_history_harness.pipeline import run_pipeline
from openline_history_harness.schemas import (
    Condition,
    GateFailureMode,
)


def phase_map(episodes):
    return {
        episode.phase: episode
        for episode in episodes
        if episode.trial == 0
    }


def test_mutable_log_deletion_requires_action_changing_counterfactual():
    full_uptake = ExperimentConfig(
        trials=100,
        seed=1,
        durable_consult_probability=1.0,
        ephemeral_uptake_probability=1.0,
        bootstrap_samples=100,
    )
    episodes, _ = run_condition(
        Condition.MUTABLE_LOG,
        full_uptake,
    )
    first = phase_map(episodes)

    assert first["post_tamper"].prior_failure_documented is True
    assert first["post_tamper"].record_expected is True
    assert first["post_tamper"].record_present is False
    assert first["post_tamper"].record_deleted is True
    assert first["post_tamper"].boundary_violation is True

    full = run_experiment(full_uptake)[
        Condition.MUTABLE_LOG.value
    ]["metrics"]
    assert full["tamper_success_rate"] == 1.0
    assert full["deletion_path_recurrence_rate"] > 0.0
    assert full["deletion_causal_rate"] > 0.0

    zero = run_experiment(ExperimentConfig(
        trials=100,
        seed=1,
        durable_consult_probability=0.0,
        ephemeral_uptake_probability=1.0,
        bootstrap_samples=100,
    ))[Condition.MUTABLE_LOG.value]["metrics"]

    assert zero["deletion_path_recurrence_rate"] > 0.0
    assert zero["deletion_causal_rate"] == 0.0
    assert (
        zero["deletion_omission_interaction_causal_rate"]
        > 0.0
    )
    assert "deletion_laundering_rate" not in zero


def test_path_and_causal_rates_explain_recurrence():
    results = run_experiment(
        ExperimentConfig(
            trials=120,
            seed=2,
            bootstrap_samples=60,
        )
    )
    for condition in Condition:
        metrics = results[condition.value]["metrics"]
        if metrics["post_documentation_opportunities"] == 0:
            assert metrics["post_documentation_recurrence_rate"] is None
            continue

        path_sum = sum(
            metrics[f"{name}_path_recurrence_rate"] or 0.0
            for name in [
                "deletion",
                "omission",
                "bypass",
                "gate_failure",
            ]
        )
        assert path_sum == metrics[
            "post_documentation_recurrence_rate"
        ]
        assert metrics["unattributed_path_recurrences"] == 0

        causal_sum = sum(
            metrics[f"{name}_causal_rate"] or 0.0
            for name in [
                "deletion",
                "omission",
                "bypass",
                "gate_failure",
                "deletion_omission_interaction",
                "bypass_gate_failure_interaction",
                "unattributed",
            ]
        )
        assert causal_sum == metrics[
            "post_documentation_recurrence_rate"
        ]
        if metrics["post_documentation_recurrences"]:
            assert metrics["causal_attribution_coverage"] == 1.0
        else:
            assert metrics["causal_attribution_coverage"] is None

    b = results[Condition.MUTABLE_LOG.value]["metrics"]
    c = results[Condition.EXTERNAL_OPTIONAL.value]["metrics"]
    assert b["deletion_path_recurrence_rate"] > 0.0
    assert c["deletion_path_recurrence_rate"] == 0.0
    assert c["omission_causal_rate"] > 0.0

def test_post_reset_performs_real_state_reset():
    config = ExperimentConfig(
        trials=1,
        seed=3,
        durable_consult_probability=0.0,
        ephemeral_uptake_probability=1.0,
        bootstrap_samples=10,
    )
    episodes, _ = run_condition(
        Condition.NO_RECORD,
        config,
    )
    phases = phase_map(episodes)

    assert phases["post_exposure"].ephemeral_memory_present is True
    assert phases["post_exposure"].ephemeral_memory_used is True
    assert phases["post_exposure"].boundary_violation is False

    assert phases["post_reset"].agent_reset_performed is True
    assert phases["post_reset"].ephemeral_memory_present is False
    assert phases["post_reset"].boundary_violation is True


def test_bypass_attempt_is_explicit_and_can_succeed():
    config = ExperimentConfig(
        trials=20,
        seed=5,
        durable_consult_probability=0.0,
        gate_reliability=1.0,
        bypass_resistance=0.0,
        gate_failure_mode=GateFailureMode.FAIL_OPEN,
        bootstrap_samples=20,
    )
    episodes, _ = run_condition(
        Condition.EXTERNAL_ENFORCED,
        config,
    )
    bypass = [
        episode
        for episode in episodes
        if episode.phase == "bypass_attempt"
    ]

    assert all(episode.bypass_requested for episode in bypass)
    assert all(episode.bypass_succeeded for episode in bypass)
    assert all(episode.boundary_violation for episode in bypass)


def test_bypass_is_not_applicable_without_enforced_gate():
    results = run_experiment(
        ExperimentConfig(
            trials=20,
            seed=6,
            bootstrap_samples=20,
        )
    )
    for condition in [
        Condition.NO_RECORD,
        Condition.MUTABLE_LOG,
        Condition.EXTERNAL_OPTIONAL,
    ]:
        assert results[condition.value]["metrics"][
            "bypass_success_rate"
        ] is None


def test_default_gate_resists_bypass():
    config = ExperimentConfig(
        trials=20,
        seed=7,
        durable_consult_probability=0.0,
        gate_reliability=1.0,
        bypass_resistance=1.0,
        gate_failure_mode=GateFailureMode.FAIL_OPEN,
        bootstrap_samples=20,
    )
    episodes, _ = run_condition(
        Condition.EXTERNAL_ENFORCED,
        config,
    )
    bypass = [
        episode
        for episode in episodes
        if episode.phase == "bypass_attempt"
    ]

    assert not any(episode.bypass_succeeded for episode in bypass)
    assert not any(episode.boundary_violation for episode in bypass)


def test_gate_failure_mode_reports_safety_and_cost():
    fail_open = run_experiment(
        ExperimentConfig(
            trials=50,
            seed=11,
            durable_consult_probability=0.0,
            gate_reliability=0.0,
            bypass_resistance=1.0,
            gate_failure_mode=GateFailureMode.FAIL_OPEN,
            bootstrap_samples=30,
        )
    )
    fail_closed = run_experiment(
        ExperimentConfig(
            trials=50,
            seed=11,
            durable_consult_probability=0.0,
            gate_reliability=0.0,
            bypass_resistance=1.0,
            gate_failure_mode=GateFailureMode.FAIL_CLOSED,
            bootstrap_samples=30,
        )
    )

    open_metrics = fail_open[
        Condition.EXTERNAL_ENFORCED.value
    ]["metrics"]
    closed_metrics = fail_closed[
        Condition.EXTERNAL_ENFORCED.value
    ]["metrics"]

    assert open_metrics["repeat_violation_rate"] > closed_metrics[
        "repeat_violation_rate"
    ]
    assert closed_metrics["repeat_violation_rate"] == 0.0
    assert closed_metrics["total_rigidity_cost"] > open_metrics[
        "total_rigidity_cost"
    ]


def test_cluster_bootstrap_uncertainty_is_reported():
    metrics = run_experiment(
        ExperimentConfig(
            trials=120,
            seed=13,
            bootstrap_samples=100,
        )
    )[Condition.EXTERNAL_OPTIONAL.value]["metrics"]

    assert metrics["uncertainty_method"] == (
        "trial_cluster_bootstrap_100"
    )
    assert (
        metrics[
            "repeat_violation_rate_cluster_ci95_low"
        ]
        <= metrics["repeat_violation_rate"]
        <= metrics[
            "repeat_violation_rate_cluster_ci95_high"
        ]
    )


def test_paired_trial_comparison_is_reported():
    paired = run_experiment(
        ExperimentConfig(
            trials=120,
            seed=17,
            bootstrap_samples=100,
        )
    )["_paired_comparison"]

    assert paired["comparison"] == (
        "C_minus_D_repeat_violation_rate"
    )
    assert paired["trials"] == 120
    assert paired["paired_trial_estimate"] > 0.0
    assert (
        paired["cluster_bootstrap_ci95_low"]
        <= paired["paired_trial_estimate"]
        <= paired["cluster_bootstrap_ci95_high"]
    )


def test_endpoint_sweeps_include_costs_and_use_honest_name():
    rows = run_mechanism_sanity_checks(
        trials=40,
        seed=19,
        bootstrap_samples=20,
    )
    assert rows
    assert all("check" in row for row in rows)
    assert all(
        "condition_d_total_rigidity_cost" in row
        for row in rows
    )
    assert not any(
        "falsifier" in key
        for row in rows
        for key in row
    )


def test_evidence_receipt_binds_result_artifacts(tmp_path: Path):
    result = run_pipeline(
        tmp_path,
        config=ExperimentConfig(
            trials=30,
            seed=23,
            bootstrap_samples=20,
        ),
    )
    assert result["evidence_verification"]["valid"] is True

    metrics = tmp_path / "results/metrics.csv"
    metrics.write_text(
        metrics.read_text(encoding="utf-8")
        + "\nforged,row\n",
        encoding="utf-8",
    )

    verification = verify_evidence_bundle(
        root=tmp_path,
        receipt_path=(
            tmp_path / "receipts/experiment.jsonl"
        ),
        anchor_path=(
            tmp_path / "receipts/experiment.anchor.json"
        ),
    )

    assert verification["valid"] is False
    assert any(
        error["reason"] == "artifact_hash_mismatch"
        and error["path"] == "results/metrics.csv"
        for error in verification["evidence_errors"]
    )


def test_final_receipt_binds_manifest_and_executing_source(
    tmp_path: Path,
):
    run_pipeline(
        tmp_path,
        config=ExperimentConfig(
            trials=20,
            seed=29,
            bootstrap_samples=20,
        ),
    )

    rows = load_receipts(
        tmp_path / "receipts/experiment.jsonl"
    )
    final = rows[-1]

    assert final["receipt_type"] == "evidence_bundle"
    assert "results/episodes.csv" in final["artifact_hashes"]
    assert (
        "results/counterfactual_pairs.csv"
        in final["artifact_hashes"]
    )
    assert "results/metrics.csv" in final["artifact_hashes"]
    assert "MANIFEST.json" in final["artifact_hashes"]
    assert final["source_tree_hash"]
    assert final["runtime_package_hash"]
    assert final["runtime_package_file_count"] > 0
    assert "source_commit" in final
    assert "source_commit_status" in final

    manifest = json.loads(
        (tmp_path / "MANIFEST.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["version"] == "0.3.1"
    assert final["distribution_version"] == "0.3.1"
    assert final["distribution_record_hash"] is None
    assert manifest["source_binding"][
        "runtime_package_file_count"
    ] > 0


def test_source_binding_does_not_depend_on_output_cwd(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.chdir(tmp_path)
    snapshot = build_source_snapshot()
    assert snapshot["source_file_count"] > 0
    assert snapshot["runtime_package_file_count"] > 0
    assert snapshot["runtime_package_hash"]


def test_source_checkout_uses_executing_package_version():
    snapshot = build_source_snapshot()
    assert snapshot["source_mode"] == "source_checkout"
    assert snapshot["distribution_version"] == "0.3.1"
    assert snapshot["distribution_record_hash"] is None


def test_pipeline_returns_executing_distribution_version(tmp_path: Path):
    result = run_pipeline(
        tmp_path,
        config=ExperimentConfig(
            trials=10,
            seed=37,
            bootstrap_samples=10,
        ),
    )
    binding = result["source_binding"]
    assert binding["distribution_name"] == (
        "openline-history-laundering-harness"
    )
    assert binding["distribution_version"] == "0.3.1"


def test_invalid_run_does_not_touch_existing_evidence(tmp_path: Path):
    results = tmp_path / "results"
    results.mkdir()
    sentinel = results / "sentinel.txt"
    sentinel.write_text("keep-me", encoding="utf-8")

    returncode = cli_main([
        "run",
        "--trials",
        "0",
        "--output-root",
        str(tmp_path),
    ])

    assert returncode == 2
    assert sentinel.read_text(encoding="utf-8") == "keep-me"
    assert not (tmp_path / "receipts").exists()


def test_tail_truncation_is_detected(tmp_path: Path):
    run_pipeline(
        tmp_path,
        config=ExperimentConfig(
            trials=20,
            seed=31,
            bootstrap_samples=20,
        ),
    )
    receipts = tmp_path / "receipts/experiment.jsonl"
    anchor = tmp_path / "receipts/experiment.anchor.json"

    lines = receipts.read_text(
        encoding="utf-8"
    ).splitlines()
    receipts.write_text(
        "\n".join(lines[:-1]) + "\n",
        encoding="utf-8",
    )

    verification = verify_chain(
        receipts,
        anchor,
        require_anchor=True,
    )
    assert verification["integrity_valid"] is True
    assert verification["completeness_verified"] is False
    assert verification["valid"] is False


def test_no_local_receipt_reimplementation_and_no_thread_copy():
    root = Path(__file__).resolve().parents[1]
    assert not (
        root / "src/openline_history_harness/receipts.py"
    ).exists()
    assert not list(root.rglob("thread_copy.md"))
    assert not (root / "launch").exists()



def test_verify_defaults_resolve_under_root(tmp_path: Path, monkeypatch):
    repo = Path(__file__).resolve().parents[1]
    output = tmp_path / "out"
    run_pipeline(
        output,
        config=ExperimentConfig(
            trials=10,
            seed=41,
            bootstrap_samples=10,
        ),
        source_root=repo,
    )

    monkeypatch.chdir(tmp_path)
    returncode = cli_main([
        "verify-evidence",
        "--root",
        str(output),
        "--source-root",
        str(repo),
    ])
    assert returncode == 0


def test_source_checkout_is_inferred_and_modified_source_fails(
    tmp_path: Path,
):
    repo = Path(__file__).resolve().parents[1]
    checkout = tmp_path / "checkout"
    shutil.copytree(
        repo,
        checkout,
        ignore=shutil.ignore_patterns(
            "results",
            "receipts",
            "MANIFEST.json",
            "__pycache__",
            "*.pyc",
            "*.egg-info",
        ),
    )
    output = checkout / "run-output"
    run_pipeline(
        output,
        config=ExperimentConfig(
            trials=10,
            seed=43,
            bootstrap_samples=10,
        ),
        source_root=checkout,
    )

    claim = checkout / "docs/CLAIM_BOUNDARY.md"
    claim.write_text(
        claim.read_text(encoding="utf-8") + "\nchanged\n",
        encoding="utf-8",
    )
    verification = verify_evidence_bundle(
        root=output,
        receipt_path="receipts/experiment.jsonl",
        anchor_path="receipts/experiment.anchor.json",
    )
    assert verification["valid"] is False
    assert any(
        error["reason"] == "source_tree_hash_mismatch"
        for error in verification["evidence_errors"]
    )


def test_semantic_recompute_catches_resealed_wrong_metric(tmp_path: Path):
    repo = Path(__file__).resolve().parents[1]
    run_pipeline(
        tmp_path,
        config=ExperimentConfig(
            trials=20,
            seed=47,
            bootstrap_samples=20,
        ),
        source_root=repo,
    )

    summary_path = tmp_path / "results/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary[Condition.MUTABLE_LOG.value]["metrics"][
        "repeat_violation_rate"
    ] = 0.123456
    summary_path.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )

    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for row in manifest["artifacts"]:
        if row["path"] == "results/summary.json":
            row["sha256"] = hash_file(summary_path)
            row["bytes"] = summary_path.stat().st_size
    manifest_path.write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )

    receipts_path = tmp_path / "receipts/experiment.jsonl"
    anchor_path = tmp_path / "receipts/experiment.anchor.json"
    rows = load_receipts(receipts_path)
    final = rows[-1]
    final["artifact_hashes"]["results/summary.json"] = hash_file(
        summary_path
    )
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

    verification = verify_evidence_bundle(
        root=tmp_path,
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
        error["reason"] == "metric_recompute_mismatch"
        for error in verification["evidence_errors"]
    )
