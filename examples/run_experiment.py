from pathlib import Path
import json

from openline_history_harness.experiment import (
    ExperimentConfig,
)
from openline_history_harness.pipeline import run_pipeline
from openline_history_harness.schemas import GateFailureMode


def main():
    config = ExperimentConfig(
        trials=500,
        seed=20260710,
        durable_consult_probability=0.35,
        ephemeral_uptake_probability=1.0,
        gate_reliability=1.0,
        bypass_resistance=1.0,
        gate_failure_mode=GateFailureMode.FAIL_OPEN,
        scope_by_environment=True,
        bootstrap_samples=1000,
    )
    result = run_pipeline(
        Path("."),
        config=config,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
