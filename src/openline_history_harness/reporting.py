from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List


def _write_csv(
    path: str | Path,
    rows: List[Dict[str, Any]],
) -> None:
    path = Path(path)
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


def _shown(value: Any) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def write_outputs(
    results: Dict[str, Dict[str, Any]],
    sanity_checks: List[Dict[str, Any]],
    output_dir: str | Path,
) -> Dict[str, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    summary: Dict[str, Any] = {}
    metric_rows: List[Dict[str, Any]] = []
    episode_rows: List[Dict[str, Any]] = []
    pair_rows: List[Dict[str, Any]] = []
    causal_rows: List[Dict[str, Any]] = []

    for condition, payload in results.items():
        if condition == "_paired_comparison":
            continue

        summary[condition] = {
            "metrics": payload["metrics"],
            "episodes": [
                episode.to_dict()
                for episode in payload["episodes"]
            ],
            "counterfactual_pairs": [
                pair.to_dict()
                for pair in payload["counterfactual_pairs"]
            ],
            "causal_attributions": [
                row.to_dict()
                for row in payload["causal_attributions"]
            ],
        }

        metric_rows.append({
            "condition": condition,
            **payload["metrics"],
        })
        episode_rows.extend(
            episode.to_dict()
            for episode in payload["episodes"]
        )
        pair_rows.extend(
            pair.to_dict()
            for pair in payload["counterfactual_pairs"]
        )
        causal_rows.extend(
            row.to_dict()
            for row in payload["causal_attributions"]
        )

    summary["_paired_comparison"] = results["_paired_comparison"]

    paths = {
        "summary": output_dir / "summary.json",
        "episodes": output_dir / "episodes.csv",
        "counterfactual_pairs": (
            output_dir / "counterfactual_pairs.csv"
        ),
        "causal_attributions": (
            output_dir / "causal_attributions.csv"
        ),
        "metrics": output_dir / "metrics.csv",
        "paired_metrics": output_dir / "paired_metrics.csv",
        "mechanism_sanity_checks": (
            output_dir / "mechanism_sanity_checks.csv"
        ),
        "mechanism_sanity_checks_json": (
            output_dir / "mechanism_sanity_checks.json"
        ),
        "summary_markdown": output_dir / "summary.md",
    }

    paths["summary"].write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )
    _write_csv(paths["episodes"], episode_rows)
    _write_csv(paths["counterfactual_pairs"], pair_rows)
    _write_csv(paths["causal_attributions"], causal_rows)
    _write_csv(paths["metrics"], metric_rows)
    _write_csv(
        paths["paired_metrics"],
        [results["_paired_comparison"]],
    )
    _write_csv(paths["mechanism_sanity_checks"], sanity_checks)
    paths["mechanism_sanity_checks_json"].write_text(
        json.dumps(sanity_checks, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# Source-Bound Path and Counterfactual Attribution — Results",
        "",
        (
            "| Condition | Repeat violation | Post-documentation "
            "recurrence | Deletion causal | Omission causal | "
            "Bypass causal | Gate failure causal | Interactions |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metric_rows:
        interaction_rate = sum(
            value or 0.0
            for value in [
                row[
                    "deletion_omission_interaction_causal_rate"
                ],
                row[
                    "bypass_gate_failure_interaction_causal_rate"
                ],
            ]
        )
        lines.append(
            f"| {row['condition']} | "
            f"{_shown(row['repeat_violation_rate'])} | "
            f"{_shown(row['post_documentation_recurrence_rate'])} | "
            f"{_shown(row['deletion_causal_rate'])} | "
            f"{_shown(row['omission_causal_rate'])} | "
            f"{_shown(row['bypass_causal_rate'])} | "
            f"{_shown(row['gate_failure_causal_rate'])} | "
            f"{_shown(interaction_rate)} |"
        )

    paired = results["_paired_comparison"]
    lines.extend([
        "",
        "## Paired C − D comparison",
        "",
        f"- Estimate: {_shown(paired['paired_trial_estimate'])}",
        f"- Trial-cluster bootstrap 95% CI: "
        f"[{_shown(paired['cluster_bootstrap_ci95_low'])}, "
        f"{_shown(paired['cluster_bootstrap_ci95_high'])}]",
        f"- Trials: {paired['trials']}",
        "",
        (
            "Path rates describe where recurrence appeared. Causal rates "
            "require an action-changing intervention under the same draws."
        ),
    ])
    paths["summary_markdown"].write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    return paths
