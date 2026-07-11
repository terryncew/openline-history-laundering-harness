from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from .evidence import (
    build_source_snapshot,
    emit_evidence_chain,
    resolve_source_checkout,
    verify_evidence_bundle,
    write_manifest,
)
from .experiment import (
    ExperimentConfig,
    run_experiment,
    run_mechanism_sanity_checks,
)
from .reporting import write_outputs


GENERATED_PATHS = (
    "results",
    "receipts",
    "MANIFEST.json",
)


def _commit_staging(
    staging_root: Path,
    output_root: Path,
) -> None:
    output_root.mkdir(parents=True, exist_ok=True)
    backup_root = Path(tempfile.mkdtemp(
        prefix=".hlh-backup-",
        dir=output_root.parent,
    ))
    replaced: list[tuple[Path, Path]] = []
    installed: list[Path] = []

    try:
        for name in GENERATED_PATHS:
            target = output_root / name
            if target.exists():
                backup = backup_root / name
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, backup)
                replaced.append((backup, target))

        for name in GENERATED_PATHS:
            staged = staging_root / name
            target = output_root / name
            if not staged.exists():
                raise RuntimeError(
                    f"staging_artifact_missing:{name}"
                )
            os.replace(staged, target)
            installed.append(target)
    except Exception:
        for target in reversed(installed):
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)
        for backup, target in reversed(replaced):
            if backup.exists():
                os.replace(backup, target)
        raise
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)


def run_pipeline(
    root: str | Path,
    *,
    config: ExperimentConfig,
    source_root: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run into a staging directory and publish evidence atomically."""

    config.validate()
    output_root = Path(root).resolve()
    parent = output_root.parent
    parent.mkdir(parents=True, exist_ok=True)
    effective_source_root = resolve_source_checkout(source_root)
    source_snapshot = build_source_snapshot(effective_source_root)

    staging_root = Path(tempfile.mkdtemp(
        prefix=".hlh-staging-",
        dir=parent,
    ))
    try:
        results = run_experiment(config)
        sanity_checks = run_mechanism_sanity_checks(
            trials=max(100, min(250, config.trials)),
            seed=config.seed,
            bootstrap_samples=max(
                100,
                min(250, config.bootstrap_samples),
            ),
        )

        output_paths = write_outputs(
            results,
            sanity_checks,
            staging_root / "results",
        )

        manifest_path = write_manifest(
            staging_root,
            version="0.3.1",
            output_paths=output_paths,
            source_snapshot=source_snapshot,
        )

        condition_metrics = {
            condition: payload["metrics"]
            for condition, payload in results.items()
            if condition != "_paired_comparison"
        }

        emit_evidence_chain(
            output_root=staging_root,
            source_snapshot=source_snapshot,
            config=config.to_dict(),
            condition_metrics=condition_metrics,
            paired_comparison=results[
                "_paired_comparison"
            ],
            output_paths=output_paths,
            manifest_path=manifest_path,
            receipt_path=(
                staging_root / "receipts/experiment.jsonl"
            ),
            anchor_path=(
                staging_root
                / "receipts/experiment.anchor.json"
            ),
        )

        staged_verification = verify_evidence_bundle(
            root=staging_root,
            receipt_path=(
                staging_root / "receipts/experiment.jsonl"
            ),
            anchor_path=(
                staging_root
                / "receipts/experiment.anchor.json"
            ),
            source_root=effective_source_root,
        )
        if not staged_verification["valid"]:
            raise RuntimeError(
                "staged_evidence_verification_failed"
            )

        _commit_staging(staging_root, output_root)

        verification = verify_evidence_bundle(
            root=output_root,
            receipt_path=(
                output_root / "receipts/experiment.jsonl"
            ),
            anchor_path=(
                output_root
                / "receipts/experiment.anchor.json"
            ),
            source_root=effective_source_root,
        )

        return {
            "config": config.to_dict(),
            "condition_metrics": condition_metrics,
            "paired_comparison": results[
                "_paired_comparison"
            ],
            "source_binding": {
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
            },
            "evidence_verification": verification,
        }
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)
