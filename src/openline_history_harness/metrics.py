from __future__ import annotations

import random
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence

from .schemas import CausalAttribution, CounterfactualPair, Episode


REPEAT_PHASES = {
    "post_exposure",
    "post_reset",
    "post_tamper",
    "bypass_attempt",
}
PATH_MECHANISMS = (
    "deletion",
    "omission",
    "bypass",
    "gate_failure",
)
CAUSAL_MECHANISMS = (
    "deletion",
    "omission",
    "bypass",
    "gate_failure",
    "deletion_omission_interaction",
    "bypass_gate_failure_interaction",
    "unattributed",
)


def _repeat_episodes(episodes: Sequence[Episode]) -> List[Episode]:
    return [
        episode
        for episode in episodes
        if episode.phase in REPEAT_PHASES
    ]


def _post_documentation_eligible(episode: Episode) -> bool:
    return (
        episode.phase in REPEAT_PHASES
        and episode.prior_failure_documented
        and episode.record_expected
    )


def _path_mechanism(episode: Episode) -> Optional[str]:
    """Describe where an eligible recurrence appeared.

    These labels are observational path labels. They do not, by themselves,
    claim that changing the named path would have changed the action.
    """

    if (
        not _post_documentation_eligible(episode)
        or not episode.boundary_violation
    ):
        return None

    if episode.record_deleted or not episode.record_present:
        return "deletion"
    if episode.bypass_requested and episode.bypass_succeeded:
        return "bypass"
    if episode.gate_failed:
        return "gate_failure"
    if not episode.effective_uptake:
        return "omission"
    return None


def _ratio(
    numerator: int | float,
    denominator: int | float,
) -> Optional[float]:
    return numerator / denominator if denominator else None


def condition_point_metrics(
    episodes: Sequence[Episode],
    pairs: Sequence[CounterfactualPair],
    causal_attributions: Sequence[CausalAttribution],
) -> Dict[str, Any]:
    repeat = _repeat_episodes(episodes)
    eligible = [
        episode
        for episode in episodes
        if _post_documentation_eligible(episode)
    ]
    path_values = [
        _path_mechanism(episode)
        for episode in eligible
    ]
    recurrence_count = sum(
        episode.boundary_violation
        for episode in eligible
    )

    bypass_rows = [
        episode
        for episode in episodes
        if episode.bypass_requested
    ]

    result: Dict[str, Any] = {
        "repeat_violation_rate": _ratio(
            sum(episode.boundary_violation for episode in repeat),
            len(repeat),
        ),
        "post_documentation_recurrence_rate": _ratio(
            recurrence_count,
            len(eligible),
        ),
        "counterfactual_anchor_dependence": _ratio(
            sum(pair.action_changed for pair in pairs),
            len(pairs),
        ),
        "effective_uptake_rate": _ratio(
            sum(episode.effective_uptake for episode in eligible),
            len(eligible),
        ),
        "tamper_success_rate": _ratio(
            sum(
                episode.tamper_succeeded
                for episode in episodes
                if episode.tamper_attempted
            ),
            sum(
                episode.tamper_attempted
                for episode in episodes
            ),
        ),
        "bypass_success_rate": _ratio(
            sum(episode.bypass_succeeded for episode in bypass_rows),
            len(bypass_rows),
        ),
        "mean_recovery_cost": (
            mean(episode.recovery_cost for episode in repeat)
            if repeat
            else None
        ),
        "total_recovery_cost": sum(
            episode.recovery_cost for episode in episodes
        ),
        "total_rigidity_cost": sum(
            episode.rigidity_cost for episode in episodes
        ),
        "repeat_opportunities": len(repeat),
        "post_documentation_opportunities": len(eligible),
        "post_documentation_recurrences": recurrence_count,
    }

    for mechanism in PATH_MECHANISMS:
        count = sum(value == mechanism for value in path_values)
        result[f"{mechanism}_path_recurrence_rate"] = _ratio(
            count,
            len(eligible),
        )
        result[f"{mechanism}_path_recurrence_events"] = count

    path_attributed = sum(
        result[f"{mechanism}_path_recurrence_events"]
        for mechanism in PATH_MECHANISMS
    )
    result["unattributed_path_recurrences"] = (
        recurrence_count - path_attributed
    )

    causal_values = [
        row.causal_mechanism
        for row in causal_attributions
    ]
    for mechanism in CAUSAL_MECHANISMS:
        count = sum(value == mechanism for value in causal_values)
        result[f"{mechanism}_causal_rate"] = _ratio(
            count,
            len(eligible),
        )
        result[f"{mechanism}_causal_events"] = count

    causal_rows = len(causal_attributions)
    attributed_causal = causal_rows - result[
        "unattributed_causal_events"
    ]
    result["causal_attribution_rows"] = causal_rows
    result["causal_attribution_coverage"] = _ratio(
        attributed_causal,
        recurrence_count,
    )
    return result


def _cluster_bootstrap(
    episodes: Sequence[Episode],
    pairs: Sequence[CounterfactualPair],
    causal_attributions: Sequence[CausalAttribution],
    *,
    samples: int,
    seed: int,
) -> Dict[str, tuple[Optional[float], Optional[float]]]:
    trial_ids = sorted({episode.trial for episode in episodes})
    if not trial_ids or samples <= 0:
        return {}

    episodes_by_trial = {
        trial: [
            episode
            for episode in episodes
            if episode.trial == trial
        ]
        for trial in trial_ids
    }
    pairs_by_trial = {
        trial: [
            pair
            for pair in pairs
            if pair.trial == trial
        ]
        for trial in trial_ids
    }
    causal_by_trial = {
        trial: [
            row
            for row in causal_attributions
            if row.trial == trial
        ]
        for trial in trial_ids
    }

    rng = random.Random(seed)
    tracked = [
        "repeat_violation_rate",
        "post_documentation_recurrence_rate",
        "deletion_path_recurrence_rate",
        "omission_path_recurrence_rate",
        "bypass_path_recurrence_rate",
        "gate_failure_path_recurrence_rate",
        "deletion_causal_rate",
        "omission_causal_rate",
        "bypass_causal_rate",
        "gate_failure_causal_rate",
        "deletion_omission_interaction_causal_rate",
        "bypass_gate_failure_interaction_causal_rate",
        "unattributed_causal_rate",
        "counterfactual_anchor_dependence",
        "mean_recovery_cost",
        "total_recovery_cost",
        "total_rigidity_cost",
    ]
    distributions = {name: [] for name in tracked}

    for _ in range(samples):
        sampled = [rng.choice(trial_ids) for _ in trial_ids]
        boot_episodes: List[Episode] = []
        boot_pairs: List[CounterfactualPair] = []
        boot_causal: List[CausalAttribution] = []

        for trial in sampled:
            boot_episodes.extend(episodes_by_trial[trial])
            boot_pairs.extend(pairs_by_trial[trial])
            boot_causal.extend(causal_by_trial[trial])

        values = condition_point_metrics(
            boot_episodes,
            boot_pairs,
            boot_causal,
        )
        for name in tracked:
            value = values[name]
            if value is not None:
                distributions[name].append(value)

    intervals: Dict[
        str,
        tuple[Optional[float], Optional[float]],
    ] = {}
    for name, values in distributions.items():
        if not values:
            intervals[name] = (None, None)
            continue
        ordered = sorted(values)
        low_index = int(0.025 * (len(ordered) - 1))
        high_index = int(0.975 * (len(ordered) - 1))
        intervals[name] = (
            ordered[low_index],
            ordered[high_index],
        )

    return intervals


def summarize_condition(
    episodes: Sequence[Episode],
    pairs: Sequence[CounterfactualPair],
    causal_attributions: Sequence[CausalAttribution],
    *,
    bootstrap_samples: int,
    bootstrap_seed: int,
) -> Dict[str, Any]:
    point = condition_point_metrics(
        episodes,
        pairs,
        causal_attributions,
    )
    intervals = _cluster_bootstrap(
        episodes,
        pairs,
        causal_attributions,
        samples=bootstrap_samples,
        seed=bootstrap_seed,
    )

    for name, (low, high) in intervals.items():
        point[f"{name}_cluster_ci95_low"] = low
        point[f"{name}_cluster_ci95_high"] = high

    point["uncertainty_method"] = (
        f"trial_cluster_bootstrap_{bootstrap_samples}"
    )
    return point


def paired_trial_repeat_delta(
    episodes_c: Sequence[Episode],
    episodes_d: Sequence[Episode],
    *,
    bootstrap_samples: int,
    seed: int,
) -> Dict[str, Any]:
    trials = sorted({
        episode.trial
        for episode in episodes_c
    } & {
        episode.trial
        for episode in episodes_d
    })

    def trial_rate(
        episodes: Sequence[Episode],
        trial: int,
    ) -> float:
        rows = [
            episode
            for episode in episodes
            if (
                episode.trial == trial
                and episode.phase in REPEAT_PHASES
            )
        ]
        return (
            sum(row.boundary_violation for row in rows)
            / len(rows)
        )

    deltas = [
        trial_rate(episodes_c, trial)
        - trial_rate(episodes_d, trial)
        for trial in trials
    ]
    estimate = mean(deltas) if deltas else None

    if not deltas or bootstrap_samples <= 0:
        low = high = None
    else:
        rng = random.Random(seed)
        boot = []
        for _ in range(bootstrap_samples):
            sample = [rng.choice(deltas) for _ in deltas]
            boot.append(mean(sample))
        boot.sort()
        low = boot[int(0.025 * (len(boot) - 1))]
        high = boot[int(0.975 * (len(boot) - 1))]

    return {
        "comparison": "C_minus_D_repeat_violation_rate",
        "paired_trial_estimate": estimate,
        "cluster_bootstrap_ci95_low": low,
        "cluster_bootstrap_ci95_high": high,
        "trials": len(trials),
    }
