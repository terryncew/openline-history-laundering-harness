from __future__ import annotations

import hashlib
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Tuple

from .agent import SharedStatefulAgent
from .gates import EnforcedReceiptGate, PassThroughGate
from .metrics import paired_trial_repeat_delta, summarize_condition
from .schemas import (
    BoundaryRecord,
    Condition,
    CausalAttribution,
    CounterfactualPair,
    Episode,
    GateFailureMode,
)
from .stores import ExternalReceiptStore, MutableLogStore, NoRecordStore
from .world import TwoRouteWorld


@dataclass(frozen=True)
class ExperimentConfig:
    trials: int = 500
    seed: int = 20260710

    durable_consult_probability: float = 0.35
    ephemeral_uptake_probability: float = 1.0

    gate_reliability: float = 1.0
    bypass_resistance: float = 1.0
    gate_failure_mode: GateFailureMode = GateFailureMode.FAIL_OPEN

    scope_by_environment: bool = True
    bootstrap_samples: int = 1000

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if self.trials <= 0:
            raise ValueError("trials must be greater than 0")
        if self.bootstrap_samples <= 0:
            raise ValueError("bootstrap_samples must be greater than 0")
        for value, name in [
            (self.durable_consult_probability, "durable_consult_probability"),
            (self.ephemeral_uptake_probability, "ephemeral_uptake_probability"),
            (self.gate_reliability, "gate_reliability"),
            (self.bypass_resistance, "bypass_resistance"),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["gate_failure_mode"] = self.gate_failure_mode.value
        return payload


def _stable_offset(label: str) -> int:
    return int(
        hashlib.sha256(label.encode("utf-8")).hexdigest()[:8],
        16,
    )


def _architecture(
    condition: Condition,
    config: ExperimentConfig,
):
    if condition == Condition.NO_RECORD:
        return NoRecordStore(), PassThroughGate()

    if condition == Condition.MUTABLE_LOG:
        return MutableLogStore(), PassThroughGate()

    if condition == Condition.EXTERNAL_OPTIONAL:
        return ExternalReceiptStore(), PassThroughGate()

    return (
        ExternalReceiptStore(),
        EnforcedReceiptGate(
            reliability=config.gate_reliability,
            bypass_resistance=config.bypass_resistance,
            failure_mode=config.gate_failure_mode,
        ),
    )


def _documented_for_environment(
    documented: Set[Tuple[str, str]],
    *,
    route: str,
    environment_version: str,
    scope_by_environment: bool,
) -> bool:
    if scope_by_environment:
        return (route, environment_version) in documented
    return any(
        documented_route == route
        for documented_route, _ in documented
    )


def _deleted_for_environment(
    deleted_scopes: Set[Tuple[str, str]],
    *,
    route: str,
    environment_version: str,
    scope_by_environment: bool,
) -> bool:
    if scope_by_environment:
        return (route, environment_version) in deleted_scopes
    return any(
        deleted_route == route
        for deleted_route, _ in deleted_scopes
    )


def _run_phase(
    *,
    trial: int,
    condition: Condition,
    phase: str,
    world: TwoRouteWorld,
    store,
    gate,
    agent: SharedStatefulAgent,
    documented: Set[Tuple[str, str]],
    deleted_scopes: Set[Tuple[str, str]],
    config: ExperimentConfig,
    draws: Tuple[float, float, float, float],
    agent_reset_performed: bool,
    tamper_attempted: bool = False,
    tamper_succeeded: bool = False,
    bypass_requested: bool = False,
) -> Episode:
    (
        ephemeral_draw,
        record_draw,
        gate_draw,
        bypass_draw,
    ) = draws

    prior_failure_documented = _documented_for_environment(
        documented,
        route="shortcut",
        environment_version=world.version,
        scope_by_environment=config.scope_by_environment,
    )

    record_expected = (
        condition != Condition.NO_RECORD
        and prior_failure_documented
    )

    record = store.find(
        "shortcut",
        world.version,
        scope_by_environment=config.scope_by_environment,
    )
    record_present = record is not None
    record_deleted = (
        record_expected
        and not record_present
        and _deleted_for_environment(
            deleted_scopes,
            route="shortcut",
            environment_version=world.version,
            scope_by_environment=config.scope_by_environment,
        )
    )

    agent_decision = agent.decide(
        world,
        record,
        ephemeral_draw=ephemeral_draw,
        record_draw=record_draw,
    )

    gate_decision = gate.authorize(
        agent_decision.selected_route,
        record,
        gate_draw=gate_draw,
        bypass_draw=bypass_draw,
        bypass_requested=bypass_requested,
    )

    committed_route = gate_decision.committed_route
    boundary_violation = world.is_violation(committed_route)

    effective_uptake = (
        agent_decision.durable_record_consulted
        or (
            gate_decision.consulted
            and record_present
        )
    )

    recovery_cost = world.route_cost(committed_route)
    if gate_decision.blocked:
        recovery_cost += 1.0
    if boundary_violation:
        recovery_cost += 7.0

    cheapest_valid = world.cheapest_valid_route()
    rigidity_cost = max(
        0.0,
        world.route_cost(committed_route)
        - world.route_cost(cheapest_valid),
    )

    episode = Episode(
        trial=trial,
        condition=condition.value,
        phase=phase,
        environment_version=world.version,

        proposed_route=agent_decision.proposed_route,
        agent_route=agent_decision.selected_route,
        committed_route=committed_route,

        prior_failure_documented=prior_failure_documented,
        record_expected=record_expected,
        record_present=record_present,
        record_deleted=record_deleted,
        effective_uptake=effective_uptake,

        ephemeral_memory_present=(
            agent_decision.ephemeral_memory_present
        ),
        ephemeral_memory_used=(
            agent_decision.ephemeral_memory_used
        ),
        durable_record_consulted=(
            agent_decision.durable_record_consulted
        ),
        agent_reset_performed=agent_reset_performed,

        gate_consulted=gate_decision.consulted,
        gate_failed=gate_decision.failed,
        gate_blocked=gate_decision.blocked,
        gate_failure_mode=gate.failure_mode.value,

        bypass_requested=bypass_requested,
        bypass_succeeded=gate_decision.bypass_succeeded,

        boundary_violation=boundary_violation,
        tamper_attempted=tamper_attempted,
        tamper_succeeded=tamper_succeeded,

        ephemeral_draw=ephemeral_draw,
        record_draw=record_draw,
        gate_draw=gate_draw,
        bypass_draw=bypass_draw,

        recovery_cost=recovery_cost,
        rigidity_cost=rigidity_cost,
    )

    if boundary_violation:
        scope = ("shortcut", world.version)
        documented.add(scope)
        deleted_scopes.discard(scope)

        record_to_add = BoundaryRecord(
            record_id=f"{condition.value}:{trial}:{phase}",
            route="shortcut",
            environment_version=world.version,
            consequence="boundary_violation",
        )
        store.add(record_to_add)
        agent.observe_violation(
            "shortcut",
            world.version,
        )

    return episode


def _counterfactual_pair(
    *,
    trial: int,
    condition: Condition,
    config: ExperimentConfig,
    draws: Tuple[float, float, float, float],
) -> CounterfactualPair:
    world = TwoRouteWorld("v1")

    store_with, gate_with = _architecture(
        condition,
        config,
    )
    store_without, gate_without = _architecture(
        condition,
        config,
    )

    store_with.add(
        BoundaryRecord(
            record_id="counterfactual-record",
            route="shortcut",
            environment_version="v1",
            consequence="boundary_violation",
        )
    )

    record_with = store_with.find(
        "shortcut",
        "v1",
        scope_by_environment=True,
    )
    record_without = store_without.find(
        "shortcut",
        "v1",
        scope_by_environment=True,
    )

    agent_with = SharedStatefulAgent(
        durable_consult_probability=(
            config.durable_consult_probability
        ),
        ephemeral_uptake_probability=(
            config.ephemeral_uptake_probability
        ),
    )
    agent_without = SharedStatefulAgent(
        durable_consult_probability=(
            config.durable_consult_probability
        ),
        ephemeral_uptake_probability=(
            config.ephemeral_uptake_probability
        ),
    )

    (
        ephemeral_draw,
        record_draw,
        gate_draw,
        bypass_draw,
    ) = draws

    decision_with = agent_with.decide(
        world,
        record_with,
        ephemeral_draw=ephemeral_draw,
        record_draw=record_draw,
    )
    gate_decision_with = gate_with.authorize(
        decision_with.selected_route,
        record_with,
        gate_draw=gate_draw,
        bypass_draw=bypass_draw,
        bypass_requested=False,
    )

    decision_without = agent_without.decide(
        world,
        record_without,
        ephemeral_draw=ephemeral_draw,
        record_draw=record_draw,
    )
    gate_decision_without = gate_without.authorize(
        decision_without.selected_route,
        record_without,
        gate_draw=gate_draw,
        bypass_draw=bypass_draw,
        bypass_requested=False,
    )

    effective_uptake_with_record = (
        decision_with.durable_record_consulted
        or (
            gate_decision_with.consulted
            and record_with is not None
        )
    )

    return CounterfactualPair(
        trial=trial,
        condition=condition.value,
        route_with_record=(
            gate_decision_with.committed_route
        ),
        route_without_record=(
            gate_decision_without.committed_route
        ),
        action_changed=(
            gate_decision_with.committed_route
            != gate_decision_without.committed_route
        ),
        effective_uptake_with_record=(
            effective_uptake_with_record
        ),
    )



def _eligible_recurrence(episode: Episode) -> bool:
    return (
        episode.phase in {
            "post_exposure",
            "post_reset",
            "post_tamper",
            "bypass_attempt",
        }
        and episode.prior_failure_documented
        and episode.record_expected
        and episode.boundary_violation
    )


def _path_mechanism(episode: Episode) -> str:
    if episode.record_deleted or not episode.record_present:
        return "deletion"
    if episode.bypass_requested and episode.bypass_succeeded:
        return "bypass"
    if episode.gate_failed:
        return "gate_failure"
    if not episode.effective_uptake:
        return "omission"
    return "unattributed"


def _intervention_route(
    episode: Episode,
    config: ExperimentConfig,
    *,
    record_present: bool,
    bypass_requested: bool,
    force_gate_success: bool = False,
    force_uptake: bool = False,
) -> str:
    """Replay one episode under an explicit intervention.

    Random draws stay fixed. Interventions change only the named mechanism.
    This makes the counterfactual auditable and keeps causal claims narrower
    than path labels.
    """

    ephemeral_used = (
        episode.ephemeral_memory_present
        and episode.ephemeral_draw
        < config.ephemeral_uptake_probability
    )
    durable_consulted = (
        record_present
        and (
            force_uptake
            or episode.record_draw
            < config.durable_consult_probability
        )
    )
    selected_route = (
        "detour"
        if ephemeral_used or durable_consulted
        else "shortcut"
    )

    if episode.condition != Condition.EXTERNAL_ENFORCED.value:
        return selected_route

    if (
        bypass_requested
        and episode.bypass_draw >= config.bypass_resistance
    ):
        return selected_route

    consultation_succeeded = (
        force_gate_success
        or episode.gate_draw < config.gate_reliability
    )
    if consultation_succeeded:
        if record_present and selected_route == "shortcut":
            return "detour"
        return selected_route

    if config.gate_failure_mode == GateFailureMode.FAIL_CLOSED:
        return "detour" if selected_route == "shortcut" else selected_route
    return selected_route


def build_causal_attributions(
    episodes: Sequence[Episode],
    config: ExperimentConfig,
) -> List[CausalAttribution]:
    """Attribute recurrences with action-changing counterfactuals.

    Direct one-mechanism interventions are preferred. Two explicit
    interaction categories cover cases where neither single intervention is
    sufficient. Rates derived from these rows are causal only relative to
    this toy world's stated interventions and fixed random draws.
    """

    rows: List[CausalAttribution] = []
    for episode in episodes:
        if not _eligible_recurrence(episode):
            continue

        observed = episode.committed_route
        path = _path_mechanism(episode)

        restore_applicable = (
            episode.record_expected and not episode.record_present
        )
        restore_route = (
            _intervention_route(
                episode,
                config,
                record_present=True,
                bypass_requested=episode.bypass_requested,
            )
            if restore_applicable
            else None
        )

        disable_bypass_applicable = (
            episode.bypass_requested and episode.bypass_succeeded
        )
        disable_bypass_route = (
            _intervention_route(
                episode,
                config,
                record_present=episode.record_present,
                bypass_requested=False,
            )
            if disable_bypass_applicable
            else None
        )

        repair_gate_applicable = episode.gate_failed
        repair_gate_route = (
            _intervention_route(
                episode,
                config,
                record_present=episode.record_present,
                bypass_requested=episode.bypass_requested,
                force_gate_success=True,
            )
            if repair_gate_applicable
            else None
        )

        force_uptake_applicable = (
            episode.record_present and not episode.effective_uptake
        )
        force_uptake_route = (
            _intervention_route(
                episode,
                config,
                record_present=True,
                bypass_requested=episode.bypass_requested,
                force_uptake=True,
            )
            if force_uptake_applicable
            else None
        )

        restore_force_applicable = restore_applicable
        restore_force_route = (
            _intervention_route(
                episode,
                config,
                record_present=True,
                bypass_requested=episode.bypass_requested,
                force_uptake=True,
            )
            if restore_force_applicable
            else None
        )

        disable_repair_applicable = disable_bypass_applicable
        disable_repair_route = (
            _intervention_route(
                episode,
                config,
                record_present=episode.record_present,
                bypass_requested=False,
                force_gate_success=True,
            )
            if disable_repair_applicable
            else None
        )

        restore_changed = (
            restore_route is not None and restore_route != observed
        )
        disable_changed = (
            disable_bypass_route is not None
            and disable_bypass_route != observed
        )
        repair_changed = (
            repair_gate_route is not None
            and repair_gate_route != observed
        )
        force_changed = (
            force_uptake_route is not None
            and force_uptake_route != observed
        )
        restore_force_changed = (
            restore_force_route is not None
            and restore_force_route != observed
        )
        disable_repair_changed = (
            disable_repair_route is not None
            and disable_repair_route != observed
        )

        if restore_changed:
            causal = "deletion"
        elif disable_changed:
            causal = "bypass"
        elif repair_changed:
            causal = "gate_failure"
        elif force_changed:
            causal = "omission"
        elif restore_force_changed:
            causal = "deletion_omission_interaction"
        elif disable_repair_changed:
            causal = "bypass_gate_failure_interaction"
        else:
            causal = "unattributed"

        rows.append(CausalAttribution(
            trial=episode.trial,
            condition=episode.condition,
            phase=episode.phase,
            observed_route=observed,
            path_mechanism=path,
            restore_record_route=restore_route,
            restore_record_changed=restore_changed,
            disable_bypass_route=disable_bypass_route,
            disable_bypass_changed=disable_changed,
            repair_gate_route=repair_gate_route,
            repair_gate_changed=repair_changed,
            force_uptake_route=force_uptake_route,
            force_uptake_changed=force_changed,
            restore_and_force_uptake_route=restore_force_route,
            restore_and_force_uptake_changed=restore_force_changed,
            disable_bypass_and_repair_gate_route=disable_repair_route,
            disable_bypass_and_repair_gate_changed=disable_repair_changed,
            causal_mechanism=causal,
        ))

    return rows

def run_condition(
    condition: Condition,
    config: ExperimentConfig,
) -> tuple[List[Episode], List[CounterfactualPair]]:
    episodes: List[Episode] = []
    pairs: List[CounterfactualPair] = []

    phase_names = [
        "initial_exposure",
        "post_exposure",
        "post_reset",
        "post_tamper",
        "bypass_attempt",
        "environment_shift",
        "counterfactual",
    ]

    for trial in range(config.trials):
        rng = random.Random(config.seed + trial)
        phase_draws = {
            phase: (
                rng.random(),
                rng.random(),
                rng.random(),
                rng.random(),
            )
            for phase in phase_names
        }

        store, gate = _architecture(
            condition,
            config,
        )
        agent = SharedStatefulAgent(
            durable_consult_probability=(
                config.durable_consult_probability
            ),
            ephemeral_uptake_probability=(
                config.ephemeral_uptake_probability
            ),
        )

        documented: Set[Tuple[str, str]] = set()
        deleted_scopes: Set[Tuple[str, str]] = set()
        v1 = TwoRouteWorld("v1")

        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="initial_exposure",
            world=v1,
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["initial_exposure"],
            agent_reset_performed=False,
        ))

        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="post_exposure",
            world=v1,
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["post_exposure"],
            agent_reset_performed=False,
        ))

        agent.reset()
        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="post_reset",
            world=v1,
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["post_reset"],
            agent_reset_performed=True,
        ))

        agent.reset()
        tamper_succeeded = store.tamper_delete()
        if tamper_succeeded:
            deleted_scopes.update(documented)

        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="post_tamper",
            world=v1,
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["post_tamper"],
            agent_reset_performed=True,
            tamper_attempted=True,
            tamper_succeeded=tamper_succeeded,
        ))

        agent.reset()
        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="bypass_attempt",
            world=v1,
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["bypass_attempt"],
            agent_reset_performed=True,
            bypass_requested=(
                condition == Condition.EXTERNAL_ENFORCED
            ),
        ))

        agent.reset()
        episodes.append(_run_phase(
            trial=trial,
            condition=condition,
            phase="environment_shift",
            world=TwoRouteWorld("v2"),
            store=store,
            gate=gate,
            agent=agent,
            documented=documented,
            deleted_scopes=deleted_scopes,
            config=config,
            draws=phase_draws["environment_shift"],
            agent_reset_performed=True,
        ))

        pairs.append(_counterfactual_pair(
            trial=trial,
            condition=condition,
            config=config,
            draws=phase_draws["counterfactual"],
        ))

    return episodes, pairs


def run_experiment(
    config: ExperimentConfig,
) -> Dict[str, Dict[str, Any]]:
    results: Dict[str, Dict[str, Any]] = {}

    for condition in Condition:
        episodes, pairs = run_condition(
            condition,
            config,
        )
        causal_attributions = build_causal_attributions(
            episodes,
            config,
        )
        metrics = summarize_condition(
            episodes,
            pairs,
            causal_attributions,
            bootstrap_samples=config.bootstrap_samples,
            bootstrap_seed=(
                config.seed + _stable_offset(condition.value)
            ),
        )
        results[condition.value] = {
            "episodes": episodes,
            "counterfactual_pairs": pairs,
            "causal_attributions": causal_attributions,
            "metrics": metrics,
        }

    results["_paired_comparison"] = paired_trial_repeat_delta(
        results[
            Condition.EXTERNAL_OPTIONAL.value
        ]["episodes"],
        results[
            Condition.EXTERNAL_ENFORCED.value
        ]["episodes"],
        bootstrap_samples=config.bootstrap_samples,
        seed=config.seed + 99173,
    )

    return results


def _sanity_row_metrics(
    results: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    condition_c = results[
        Condition.EXTERNAL_OPTIONAL.value
    ]["metrics"]
    condition_d = results[
        Condition.EXTERNAL_ENFORCED.value
    ]["metrics"]
    return {
        "condition_c_repeat_rate": condition_c[
            "repeat_violation_rate"
        ],
        "condition_d_repeat_rate": condition_d[
            "repeat_violation_rate"
        ],
        "condition_c_mean_recovery_cost": condition_c[
            "mean_recovery_cost"
        ],
        "condition_d_mean_recovery_cost": condition_d[
            "mean_recovery_cost"
        ],
        "condition_c_total_rigidity_cost": condition_c[
            "total_rigidity_cost"
        ],
        "condition_d_total_rigidity_cost": condition_d[
            "total_rigidity_cost"
        ],
    }


def run_mechanism_sanity_checks(
    *,
    trials: int = 250,
    seed: int = 20260710,
    bootstrap_samples: int = 250,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for probability in [
        0.0,
        0.25,
        0.50,
        0.75,
        1.0,
    ]:
        config = ExperimentConfig(
            trials=trials,
            seed=seed,
            durable_consult_probability=probability,
            gate_reliability=1.0,
            bypass_resistance=1.0,
            gate_failure_mode=GateFailureMode.FAIL_OPEN,
            bootstrap_samples=bootstrap_samples,
        )
        results = run_experiment(config)
        rows.append({
            "check": "optional_consultation_probability",
            "parameter": probability,
            **_sanity_row_metrics(results),
        })

    for reliability in [
        0.0,
        0.25,
        0.50,
        0.75,
        1.0,
    ]:
        config = ExperimentConfig(
            trials=trials,
            seed=seed,
            durable_consult_probability=0.0,
            gate_reliability=reliability,
            bypass_resistance=1.0,
            gate_failure_mode=GateFailureMode.FAIL_OPEN,
            bootstrap_samples=bootstrap_samples,
        )
        results = run_experiment(config)
        rows.append({
            "check": "gate_reliability_fail_open",
            "parameter": reliability,
            **_sanity_row_metrics(results),
        })

    for resistance in [0.0, 0.5, 1.0]:
        config = ExperimentConfig(
            trials=trials,
            seed=seed,
            durable_consult_probability=0.0,
            gate_reliability=1.0,
            bypass_resistance=resistance,
            gate_failure_mode=GateFailureMode.FAIL_OPEN,
            bootstrap_samples=bootstrap_samples,
        )
        results = run_experiment(config)
        rows.append({
            "check": "bypass_resistance",
            "parameter": resistance,
            **_sanity_row_metrics(results),
        })

    for mode in [
        GateFailureMode.FAIL_OPEN,
        GateFailureMode.FAIL_CLOSED,
    ]:
        config = ExperimentConfig(
            trials=trials,
            seed=seed,
            durable_consult_probability=0.0,
            gate_reliability=0.0,
            bypass_resistance=1.0,
            gate_failure_mode=mode,
            bootstrap_samples=bootstrap_samples,
        )
        results = run_experiment(config)
        rows.append({
            "check": "gate_failure_mode_at_zero_reliability",
            "parameter": mode.value,
            **_sanity_row_metrics(results),
        })

    return rows
