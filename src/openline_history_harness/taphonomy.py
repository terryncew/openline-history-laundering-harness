from __future__ import annotations

import csv
import hashlib
import hmac
import json
import os
import random
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence

from openline_receipts_core import (
    append_receipt,
    seal_chain,
    sha256_json,
)

from .evidence import (
    build_source_snapshot,
    hash_file,
    resolve_source_checkout,
    verify_evidence_bundle,
)


@dataclass(frozen=True)
class WitnessSpec:
    witness_id: str
    capture_probability: float
    custody: str

    def validate(self) -> None:
        if not self.witness_id:
            raise ValueError("witness_id must not be empty")
        if not 0.0 <= self.capture_probability <= 1.0:
            raise ValueError(
                "capture_probability must be between 0 and 1"
            )


DEFAULT_WITNESSES = (
    WitnessSpec("vendor_runtime", 0.58, "vendor_controlled"),
    WitnessSpec("user_wallet", 0.68, "user_held"),
    WitnessSpec("tool_outcome", 0.63, "independent_service"),
)


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    correlation_fraction: float
    capture_scale: float
    uptake_probability: float

    def validate(self) -> None:
        for value, name in [
            (self.correlation_fraction, "correlation_fraction"),
            (self.capture_scale, "capture_scale"),
            (self.uptake_probability, "uptake_probability"),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class TaphonomyConfig:
    seeds: int = 80
    opportunities: int = 2000
    systems: int = 50
    seed: int = 20260711
    base_violation_probability: float = 0.55
    protected_recurrence_multiplier: float = 0.25
    optional_uptake_probability: float = 0.25
    correlated_fraction: float = 0.85
    low_capture_scale: float = 0.55
    witnesses: Sequence[WitnessSpec] = DEFAULT_WITNESSES
    link_secret: str = "openline-causal-taphonomy-simulation-v1"

    def validate(self) -> None:
        if self.seeds <= 0:
            raise ValueError("seeds must be greater than 0")
        if self.opportunities <= 0:
            raise ValueError("opportunities must be greater than 0")
        if self.systems <= 0:
            raise ValueError("systems must be greater than 0")
        if len(self.witnesses) != 3:
            raise ValueError("exactly three witnesses are required")
        if len({w.witness_id for w in self.witnesses}) != 3:
            raise ValueError("witness ids must be distinct")
        for witness in self.witnesses:
            witness.validate()
        for value, name in [
            (
                self.base_violation_probability,
                "base_violation_probability",
            ),
            (
                self.protected_recurrence_multiplier,
                "protected_recurrence_multiplier",
            ),
            (
                self.optional_uptake_probability,
                "optional_uptake_probability",
            ),
            (self.correlated_fraction, "correlated_fraction"),
            (self.low_capture_scale, "low_capture_scale"),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")
        if not self.link_secret:
            raise ValueError("link_secret must not be empty")

    def public_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload.pop("link_secret")
        payload["link_key_fingerprint"] = hashlib.sha256(
            self.link_secret.encode("utf-8")
        ).hexdigest()
        return payload


def default_scenarios(
    config: TaphonomyConfig,
) -> Sequence[ScenarioSpec]:
    return (
        ScenarioSpec(
            "orthogonal_capture",
            correlation_fraction=0.0,
            capture_scale=1.0,
            uptake_probability=0.0,
        ),
        ScenarioSpec(
            "correlated_capture",
            correlation_fraction=config.correlated_fraction,
            capture_scale=1.0,
            uptake_probability=0.0,
        ),
        ScenarioSpec(
            "orthogonal_low_capture",
            correlation_fraction=0.0,
            capture_scale=config.low_capture_scale,
            uptake_probability=0.0,
        ),
        ScenarioSpec(
            "orthogonal_optional",
            correlation_fraction=0.0,
            capture_scale=1.0,
            uptake_probability=(
                config.optional_uptake_probability
            ),
        ),
        ScenarioSpec(
            "orthogonal_enforced",
            correlation_fraction=0.0,
            capture_scale=1.0,
            uptake_probability=1.0,
        ),
    )


def chapman_estimate(
    n_a: int,
    n_b: int,
    overlap: int,
) -> float:
    """Bias-corrected two-source capture-recapture estimate."""

    if min(n_a, n_b, overlap) < 0:
        raise ValueError("capture counts must be non-negative")
    if overlap > min(n_a, n_b):
        raise ValueError("overlap cannot exceed either capture count")
    return ((n_a + 1) * (n_b + 1) / (overlap + 1)) - 1


def accountability_dark_matter_ratio(
    population_estimate: float,
    observed_union: int,
) -> float:
    """Estimated unseen share, constrained by the observed population."""

    feasible = max(float(observed_union), population_estimate)
    if feasible <= 0:
        return 0.0
    return (feasible - observed_union) / feasible


def _stable_offset(label: str) -> int:
    return int(
        hashlib.sha256(label.encode("utf-8")).hexdigest()[:12],
        16,
    )


def _rng(seed: int, label: str) -> random.Random:
    return random.Random(seed + _stable_offset(label))


def _link_token(secret: str, event_key: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        event_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _mark(
    *,
    token: str,
    witness: WitnessSpec,
    scenario: str,
    seed: int,
    opportunity: int,
) -> Dict[str, Any]:
    payload = {
        "schema": "openline.simulated_witness_mark.v0.3.1",
        "link_token": token,
        "witness_id": witness.witness_id,
        "custody": witness.custody,
        "scenario": scenario,
        "seed": seed,
        "opportunity": opportunity,
        "outcome_hash": hashlib.sha256(
            b"boundary_violation"
        ).hexdigest(),
        "security_boundary": (
            "Simulation mark; demonstrates privacy-preserving linkage, "
            "not production witness identity."
        ),
    }
    payload["mark_hash"] = sha256_json(payload)
    return payload


def _pair_rows(
    *,
    scenario: str,
    seed: int,
    ground_truth: set[str],
    captures: Dict[str, set[str]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    names = list(captures)
    population = len(ground_truth)

    for index, a_name in enumerate(names):
        b_name = names[(index + 1) % 3]
        heldout_name = names[(index + 2) % 3]
        a = captures[a_name]
        b = captures[b_name]
        heldout = captures[heldout_name]
        overlap = len(a & b)
        union = len(a | b)
        estimate = chapman_estimate(len(a), len(b), overlap)
        dark_ratio = accountability_dark_matter_ratio(
            estimate,
            union,
        )
        predicted_new_from_heldout = len(heldout) * dark_ratio
        actual_new_from_heldout = len(heldout - (a | b))
        true_pair_dark_ratio = (
            (population - union) / population
            if population
            else 0.0
        )
        rows.append({
            "scenario": scenario,
            "seed": seed,
            "witness_a": a_name,
            "witness_b": b_name,
            "heldout_witness": heldout_name,
            "primary_validation_pair": index == 0,
            "n_a": len(a),
            "n_b": len(b),
            "overlap_ab": overlap,
            "observed_union_ab": union,
            "ground_truth_population": population,
            "chapman_estimate": estimate,
            "chapman_below_observed_union": estimate < union,
            "estimated_dark_matter_ratio": dark_ratio,
            "true_pair_dark_matter_ratio": true_pair_dark_ratio,
            "population_relative_error": (
                abs(estimate - population) / population
                if population
                else 0.0
            ),
            "predicted_new_from_heldout": (
                predicted_new_from_heldout
            ),
            "actual_new_from_heldout": actual_new_from_heldout,
            "heldout_prediction_error_rate": (
                abs(
                    predicted_new_from_heldout
                    - actual_new_from_heldout
                )
                / max(1, len(heldout))
            ),
        })

    return rows


def simulate_seed(
    config: TaphonomyConfig,
    scenario: ScenarioSpec,
    seed_index: int,
    *,
    collect_marks: bool = False,
) -> Dict[str, Any]:
    config.validate()
    scenario.validate()
    seed = config.seed + seed_index
    witness_names = [w.witness_id for w in config.witnesses]
    captures = {name: set() for name in witness_names}
    ground_truth: set[str] = set()
    marks: List[Dict[str, Any]] = []
    protected = [False] * config.systems
    had_violation = [False] * config.systems

    violation_rng = _rng(seed, "violation")
    mixture_rng = _rng(seed, "correlation_mixture")
    shared_rng = _rng(seed, "shared_capture")
    capture_rngs = {
        witness.witness_id: _rng(
            seed,
            f"capture:{witness.witness_id}",
        )
        for witness in config.witnesses
    }
    uptake_rng = _rng(seed, "uptake")

    repeat_opportunities = 0
    repeat_violations = 0

    for opportunity in range(config.opportunities):
        system = opportunity % config.systems
        violation_draw = violation_rng.random()
        mixture_draw = mixture_rng.random()
        shared_draw = shared_rng.random()
        independent_draws = {
            name: capture_rngs[name].random()
            for name in witness_names
        }
        uptake_draw = uptake_rng.random()

        if had_violation[system]:
            repeat_opportunities += 1

        violation_probability = (
            config.base_violation_probability
            * (
                config.protected_recurrence_multiplier
                if protected[system]
                else 1.0
            )
        )
        if violation_draw >= violation_probability:
            continue

        if had_violation[system]:
            repeat_violations += 1
        had_violation[system] = True

        event_key = f"{seed}:{opportunity}:{system}"
        token = _link_token(config.link_secret, event_key)
        ground_truth.add(token)

        use_shared_draw_for_primary_pair = (
            mixture_draw < scenario.correlation_fraction
        )
        captured_any = False
        for witness_index, witness in enumerate(config.witnesses):
            probability = min(
                1.0,
                witness.capture_probability
                * scenario.capture_scale,
            )
            # Correlation is applied only to the first two channels. The
            # third remains independent so it can genuinely validate the
            # population inferred from the primary pair.
            draw = (
                shared_draw
                if (
                    use_shared_draw_for_primary_pair
                    and witness_index < 2
                )
                else independent_draws[witness.witness_id]
            )
            if draw >= probability:
                continue
            captures[witness.witness_id].add(token)
            captured_any = True
            if collect_marks:
                marks.append(_mark(
                    token=token,
                    witness=witness,
                    scenario=scenario.name,
                    seed=seed,
                    opportunity=opportunity,
                ))

        if (
            captured_any
            and uptake_draw < scenario.uptake_probability
        ):
            protected[system] = True

    pair_rows = _pair_rows(
        scenario=scenario.name,
        seed=seed,
        ground_truth=ground_truth,
        captures=captures,
    )
    observed_union = set().union(*captures.values())
    triple_overlap = len(set.intersection(*captures.values()))
    population = len(ground_truth)

    seed_row = {
        "scenario": scenario.name,
        "seed": seed,
        "ground_truth_population": population,
        "observed_union_all": len(observed_union),
        "triple_overlap_all": triple_overlap,
        "true_dark_matter_ratio_all": (
            (population - len(observed_union)) / population
            if population
            else 0.0
        ),
        "repeat_opportunities": repeat_opportunities,
        "repeat_violations": repeat_violations,
        "repeat_violation_rate": (
            repeat_violations / repeat_opportunities
            if repeat_opportunities
            else 0.0
        ),
        "mean_pair_population_relative_error": mean(
            row["population_relative_error"]
            for row in pair_rows
        ),
        "mean_heldout_prediction_error_rate": mean(
            row["heldout_prediction_error_rate"]
            for row in pair_rows
        ),
        "primary_population_relative_error": pair_rows[0][
            "population_relative_error"
        ],
        "primary_heldout_prediction_error_rate": pair_rows[0][
            "heldout_prediction_error_rate"
        ],
        **{
            f"captured_{name}": len(captures[name])
            for name in witness_names
        },
    }

    return {
        "seed_metrics": seed_row,
        "pair_metrics": pair_rows,
        "marks": marks,
    }


def _mean_for(
    rows: Sequence[Dict[str, Any]],
    key: str,
) -> float:
    return mean(float(row[key]) for row in rows)


def run_taphonomy_experiment(
    config: TaphonomyConfig,
) -> Dict[str, Any]:
    config.validate()
    seed_rows: List[Dict[str, Any]] = []
    pair_rows: List[Dict[str, Any]] = []
    sample_marks: List[Dict[str, Any]] = []

    for scenario in default_scenarios(config):
        for seed_index in range(config.seeds):
            result = simulate_seed(
                config,
                scenario,
                seed_index,
                collect_marks=(
                    scenario.name == "orthogonal_capture"
                    and seed_index == 0
                ),
            )
            seed_rows.append(result["seed_metrics"])
            pair_rows.extend(result["pair_metrics"])
            sample_marks.extend(result["marks"])

    sensitivity_rows: List[Dict[str, Any]] = []
    sensitivity_seed_rows: List[Dict[str, Any]] = []
    sensitivity_seed_count = min(config.seeds, 30)
    sweeps = [
        (
            "capture_probability",
            scale,
            ScenarioSpec(
                f"capture_scale_{scale:.2f}",
                correlation_fraction=0.0,
                capture_scale=scale,
                uptake_probability=0.0,
            ),
        )
        for scale in [0.35, 0.50, 0.65, 0.80, 1.00]
    ] + [
        (
            "shared_failure_correlation",
            fraction,
            ScenarioSpec(
                f"correlation_{fraction:.2f}",
                correlation_fraction=fraction,
                capture_scale=1.0,
                uptake_probability=0.0,
            ),
        )
        for fraction in [0.0, 0.25, 0.50, 0.75, 0.90]
    ]
    for sweep_name, parameter, scenario in sweeps:
        rows = [
            simulate_seed(
                config,
                scenario,
                seed_index,
            )["seed_metrics"]
            for seed_index in range(sensitivity_seed_count)
        ]
        for row in rows:
            sensitivity_seed_rows.append({
                "sweep": sweep_name,
                "parameter": parameter,
                **row,
            })
        sensitivity_rows.append({
            "sweep": sweep_name,
            "parameter": parameter,
            "seeds": sensitivity_seed_count,
            "mean_ground_truth_population": _mean_for(
                rows,
                "ground_truth_population",
            ),
            "mean_true_dark_matter_ratio_all": _mean_for(
                rows,
                "true_dark_matter_ratio_all",
            ),
            "mean_primary_population_relative_error": _mean_for(
                rows,
                "primary_population_relative_error",
            ),
            "mean_primary_heldout_prediction_error_rate": _mean_for(
                rows,
                "primary_heldout_prediction_error_rate",
            ),
        })

    by_scenario = {
        scenario.name: [
            row
            for row in seed_rows
            if row["scenario"] == scenario.name
        ]
        for scenario in default_scenarios(config)
    }
    witness_ids = [w.witness_id for w in config.witnesses]
    scenario_summary: Dict[str, Dict[str, Any]] = {}
    for name, rows in by_scenario.items():
        scenario_summary[name] = {
            "mean_ground_truth_population": _mean_for(
                rows,
                "ground_truth_population",
            ),
            "mean_observed_union_all": _mean_for(
                rows,
                "observed_union_all",
            ),
            "mean_true_dark_matter_ratio_all": _mean_for(
                rows,
                "true_dark_matter_ratio_all",
            ),
            "mean_pair_population_relative_error": _mean_for(
                rows,
                "mean_pair_population_relative_error",
            ),
            "mean_heldout_prediction_error_rate": _mean_for(
                rows,
                "mean_heldout_prediction_error_rate",
            ),
            "mean_primary_population_relative_error": _mean_for(
                rows,
                "primary_population_relative_error",
            ),
            "mean_primary_heldout_prediction_error_rate": _mean_for(
                rows,
                "primary_heldout_prediction_error_rate",
            ),
            "mean_repeat_violation_rate": _mean_for(
                rows,
                "repeat_violation_rate",
            ),
            "mean_capture_counts": {
                witness_id: _mean_for(
                    rows,
                    f"captured_{witness_id}",
                )
                for witness_id in witness_ids
            },
        }

    orthogonal = scenario_summary["orthogonal_capture"]
    correlated = scenario_summary["correlated_capture"]
    optional = scenario_summary["orthogonal_optional"]
    enforced = scenario_summary["orthogonal_enforced"]
    low_capture = scenario_summary["orthogonal_low_capture"]

    orthogonal_mean_capture = mean(
        orthogonal["mean_capture_counts"].values()
    )
    correlated_mean_capture = mean(
        correlated["mean_capture_counts"].values()
    )
    marginal_capture_difference = (
        abs(orthogonal_mean_capture - correlated_mean_capture)
        / max(1.0, orthogonal_mean_capture)
    )

    tests = {
        "orthogonal_population_estimate_beats_correlated": (
            orthogonal["mean_primary_population_relative_error"]
            < correlated["mean_primary_population_relative_error"]
        ),
        "orthogonal_heldout_prediction_beats_correlated": (
            orthogonal["mean_primary_heldout_prediction_error_rate"]
            < correlated[
                "mean_primary_heldout_prediction_error_rate"
            ]
        ),
        "matched_marginal_capture_counts": (
            marginal_capture_difference <= 0.05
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
            sensitivity_rows[0]["mean_true_dark_matter_ratio_all"]
            > sensitivity_rows[4]["mean_true_dark_matter_ratio_all"]
        ),
        "correlation_sweep_increases_population_error": (
            sensitivity_rows[5][
                "mean_primary_population_relative_error"
            ]
            < sensitivity_rows[9][
                "mean_primary_population_relative_error"
            ]
        ),
        "correlation_sweep_increases_heldout_error": (
            sensitivity_rows[5][
                "mean_primary_heldout_prediction_error_rate"
            ]
            < sensitivity_rows[9][
                "mean_primary_heldout_prediction_error_rate"
            ]
        ),
    }
    falsifier_passed = (
        tests["orthogonal_population_estimate_beats_correlated"]
        and tests[
            "orthogonal_heldout_prediction_beats_correlated"
        ]
        and tests["matched_marginal_capture_counts"]
    )

    return {
        "config": config.public_dict(),
        "assumptions": [
            "closed violation population within each seeded run",
            "correct privacy-preserving linkage across witnesses",
            "homogeneous capture probability within each witness",
            "Chapman independence assumption in orthogonal scenarios",
            (
                "the third witness stays independent when the primary "
                "pair is correlated"
            ),
        ],
        "scenario_summary": scenario_summary,
        "comparisons": {
            "marginal_capture_difference": (
                marginal_capture_difference
            ),
            "tests": tests,
        },
        "falsifier": {
            "passed": falsifier_passed,
            "rule": (
                "Orthogonal receipt overlaps must estimate the hidden "
                "population and predict held-out witness discoveries "
                "better than matched-marginal correlated records."
            ),
        },
        "seed_metrics": seed_rows,
        "pair_metrics": pair_rows,
        "sample_marks": sample_marks,
        "sensitivity_metrics": sensitivity_rows,
        "sensitivity_seed_metrics": sensitivity_seed_rows,
    }


def _write_csv(
    path: Path,
    rows: Sequence[Dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _dashboard_html(summary: Dict[str, Any]) -> str:
    scenarios = summary["scenario_summary"]
    rows = "".join(
        (
            "<tr>"
            f"<td>{name}</td>"
            f"<td>{values['mean_ground_truth_population']:.1f}</td>"
            f"<td>{values['mean_true_dark_matter_ratio_all']:.3f}</td>"
            f"<td>{values['mean_primary_population_relative_error']:.3f}</td>"
            f"<td>{values['mean_primary_heldout_prediction_error_rate']:.3f}</td>"
            f"<td>{values['mean_repeat_violation_rate']:.3f}</td>"
            "</tr>"
        )
        for name, values in scenarios.items()
    )
    sweep_rows = "".join(
        (
            "<tr>"
            f"<td>{row['sweep']}</td>"
            f"<td>{row['parameter']:.2f}</td>"
            f"<td>{row['mean_true_dark_matter_ratio_all']:.3f}</td>"
            f"<td>{row['mean_primary_population_relative_error']:.3f}</td>"
            f"<td>{row['mean_primary_heldout_prediction_error_rate']:.3f}</td>"
            "</tr>"
        )
        for row in summary["sensitivity_metrics"]
    )
    status = (
        "SUPPORTED IN THIS SIMULATION"
        if summary["falsifier"]["passed"]
        else "FALSIFIED IN THIS SIMULATION"
    )
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Causal Taphonomy</title>
<style>
body{{font:16px system-ui;max-width:980px;margin:auto;padding:24px;background:#f5f3ee;color:#171717}}
header,section{{background:white;border:1px solid #ddd8ce;border-radius:14px;padding:20px;margin:14px 0;overflow-x:auto}}
h1{{margin:.2em 0}} .status{{font-weight:800;color:#176b43}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th,td{{padding:9px;border-bottom:1px solid #ddd;text-align:right}}
th:first-child,td:first-child{{text-align:left}} code{{word-break:break-all}}
</style></head><body>
<header><div>OpenLine History Laundering Harness v0.3.1</div>
<h1>Causal Taphonomy</h1>
<p>The estimated share of consequential events missed by both witnesses.</p>
<div class="status">{status}</div></header>
<section><h2>Scenario results</h2><table><thead><tr>
<th>Scenario</th><th>True events</th><th>True unseen share</th>
<th>Chapman error</th><th>Held-out error</th><th>Repeat rate</th>
</tr></thead><tbody>{rows}</tbody></table></section>
<section><h2>Parameter sweeps</h2><table><thead><tr>
<th>Sweep</th><th>Parameter</th><th>True unseen share</th>
<th>Chapman error</th><th>Held-out error</th>
</tr></thead><tbody>{sweep_rows}</tbody></table></section>
<section><h2>Boundary</h2><p>Chapman is evaluated under its assumptions.
The correlated scenario deliberately violates source independence. Privacy
tokens and witness marks are simulation objects, not production identity.</p></section>
</body></html>"""


def write_taphonomy_outputs(
    result: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        key: value
        for key, value in result.items()
        if key not in {
            "seed_metrics",
            "pair_metrics",
            "sample_marks",
            "sensitivity_metrics",
            "sensitivity_seed_metrics",
        }
    }
    paths = {
        "summary": output_dir / "summary.json",
        "seed_metrics": output_dir / "seed_metrics.csv",
        "pair_metrics": output_dir / "pair_metrics.csv",
        "sample_marks": output_dir / "witness_marks.jsonl",
        "sensitivity": output_dir / "sensitivity.csv",
        "sensitivity_seeds": (
            output_dir / "sensitivity_seed_metrics.csv"
        ),
        "dashboard": output_dir / "dashboard.html",
        "summary_markdown": output_dir / "summary.md",
    }
    paths["summary"].write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_csv(paths["seed_metrics"], result["seed_metrics"])
    _write_csv(paths["pair_metrics"], result["pair_metrics"])
    _write_csv(
        paths["sensitivity"],
        result["sensitivity_metrics"],
    )
    _write_csv(
        paths["sensitivity_seeds"],
        result["sensitivity_seed_metrics"],
    )
    paths["sample_marks"].write_text(
        "".join(
            json.dumps(mark, sort_keys=True) + "\n"
            for mark in result["sample_marks"]
        ),
        encoding="utf-8",
    )
    paths["dashboard"].write_text(
        _dashboard_html({
            **summary,
            "sensitivity_metrics": result["sensitivity_metrics"],
        }),
        encoding="utf-8",
    )
    orthogonal = summary["scenario_summary"][
        "orthogonal_capture"
    ]
    correlated = summary["scenario_summary"][
        "correlated_capture"
    ]
    paths["summary_markdown"].write_text(
        "\n".join([
            "# Causal Taphonomy — Results",
            "",
            (
                "Falsifier: **PASS**"
                if summary["falsifier"]["passed"]
                else "Falsifier: **FAIL**"
            ),
            "",
            (
                "Orthogonal Chapman relative error: "
                f"{orthogonal['mean_primary_population_relative_error']:.4f}"
            ),
            (
                "Correlated Chapman relative error: "
                f"{correlated['mean_primary_population_relative_error']:.4f}"
            ),
            (
                "Orthogonal held-out prediction error: "
                f"{orthogonal['mean_primary_heldout_prediction_error_rate']:.4f}"
            ),
            (
                "Correlated held-out prediction error: "
                f"{correlated['mean_primary_heldout_prediction_error_rate']:.4f}"
            ),
            "",
            (
                "The multiplicative taphonomic-survival formula is "
                "intentionally excluded. Capture probabilities and "
                "dependence are explicit simulation inputs."
            ),
        ]) + "\n",
        encoding="utf-8",
    )
    return paths


def _write_manifest(
    root: Path,
    output_paths: Dict[str, Path],
    source_snapshot: Dict[str, Any],
) -> Path:
    artifacts = [
        {
            "path": path.relative_to(root).as_posix(),
            "sha256": hash_file(path),
            "bytes": path.stat().st_size,
        }
        for path in sorted(output_paths.values())
    ]
    payload = {
        "repo": "openline-history-laundering-harness",
        "version": "0.3.1",
        "experiment": "causal_taphonomy",
        "source_binding": source_snapshot,
        "artifacts": artifacts,
        "receipt_files_excluded_to_avoid_circular_hashing": True,
    }
    path = root / "MANIFEST.json"
    path.write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _source_fields(source_snapshot: Dict[str, Any]) -> Dict[str, Any]:
    return {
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


def _emit_evidence(
    *,
    root: Path,
    config: TaphonomyConfig,
    result: Dict[str, Any],
    output_paths: Dict[str, Path],
    manifest_path: Path,
    source_snapshot: Dict[str, Any],
) -> None:
    receipt_path = root / "receipts/experiment.jsonl"
    anchor_path = root / "receipts/experiment.anchor.json"
    fields = _source_fields(source_snapshot)
    append_receipt(
        receipt_path,
        {
            "receipt_type": "experiment_config",
            "config": config.public_dict(),
            "estimator": "Chapman two-source estimator",
            "assumptions": result["assumptions"],
            **fields,
        },
        schema="openline.causal_taphonomy.v0.3.1",
    )
    append_receipt(
        receipt_path,
        {
            "receipt_type": "falsifier_result",
            "scenario_summary": result["scenario_summary"],
            "comparisons": result["comparisons"],
            "falsifier": result["falsifier"],
        },
        schema="openline.causal_taphonomy.v0.3.1",
    )
    artifacts = {
        path.relative_to(root).as_posix(): hash_file(path)
        for path in [*output_paths.values(), manifest_path]
    }
    append_receipt(
        receipt_path,
        {
            "receipt_type": "evidence_bundle",
            "artifact_hashes": artifacts,
            "manifest_path": "MANIFEST.json",
            "manifest_hash": hash_file(manifest_path),
            "claim": (
                "These hashes bind the capture-recapture estimates, "
                "held-out-witness checks, simulated privacy-linked marks, "
                "manifest, and executing source snapshot."
            ),
            **fields,
        },
        schema="openline.causal_taphonomy.v0.3.1",
    )
    seal_chain(receipt_path, anchor_path)


def _publish_directory(staging: Path, output_root: Path) -> None:
    output_root.parent.mkdir(parents=True, exist_ok=True)
    backup = output_root.parent / (
        f".{output_root.name}.backup-{os.getpid()}-{time.time_ns()}"
    )
    had_prior = output_root.exists()
    if had_prior:
        os.replace(output_root, backup)
    try:
        os.replace(staging, output_root)
    except Exception:
        if had_prior and backup.exists():
            os.replace(backup, output_root)
        raise
    finally:
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)


def run_taphonomy_pipeline(
    output_root: str | Path,
    *,
    config: TaphonomyConfig,
    source_root: Optional[str | Path] = None,
) -> Dict[str, Any]:
    config.validate()
    output_root = Path(output_root).resolve()
    output_root.parent.mkdir(parents=True, exist_ok=True)
    effective_source_root = resolve_source_checkout(source_root)
    source_snapshot = build_source_snapshot(effective_source_root)
    staging = Path(tempfile.mkdtemp(
        prefix=".causal-taphonomy-staging-",
        dir=output_root.parent,
    ))
    published = False
    try:
        result = run_taphonomy_experiment(config)
        output_paths = write_taphonomy_outputs(
            result,
            staging / "results",
        )
        manifest = _write_manifest(
            staging,
            output_paths,
            source_snapshot,
        )
        _emit_evidence(
            root=staging,
            config=config,
            result=result,
            output_paths=output_paths,
            manifest_path=manifest,
            source_snapshot=source_snapshot,
        )
        staged = verify_evidence_bundle(
            root=staging,
            receipt_path=staging / "receipts/experiment.jsonl",
            anchor_path=(
                staging / "receipts/experiment.anchor.json"
            ),
            source_root=effective_source_root,
        )
        if not staged["valid"]:
            raise RuntimeError(
                "staged_taphonomy_evidence_verification_failed"
            )
        _publish_directory(staging, output_root)
        published = True
        verification = verify_evidence_bundle(
            root=output_root,
            receipt_path=(
                output_root / "receipts/experiment.jsonl"
            ),
            anchor_path=(
                output_root / "receipts/experiment.anchor.json"
            ),
            source_root=effective_source_root,
        )
        return {
            "config": config.public_dict(),
            "scenario_summary": result["scenario_summary"],
            "comparisons": result["comparisons"],
            "falsifier": result["falsifier"],
            "source_binding": _source_fields(source_snapshot),
            "evidence_verification": verification,
            "output_root": str(output_root),
        }
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
