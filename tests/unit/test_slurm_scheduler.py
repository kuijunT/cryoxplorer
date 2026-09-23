from pathlib import Path

import pytest

from airss_benchmark.slurm.scheduler import build_sbatch_command, query_jobs, submit_job


def write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def test_submit_job_parses_parsable_cluster_output(tmp_path: Path) -> None:
    sbatch = tmp_path / "sbatch"
    write_executable(sbatch, "printf '9876;cluster-a\\n'")

    assert submit_job([str(sbatch), "--parsable", "job.sbatch"]) == "9876"


def test_submit_job_rejects_invalid_output(tmp_path: Path) -> None:
    sbatch = tmp_path / "sbatch"
    write_executable(sbatch, "printf 'submitted\\n'")

    with pytest.raises(RuntimeError, match="job ID"):
        submit_job([str(sbatch), "--parsable", "job.sbatch"])


def test_build_sbatch_command_can_exclude_unhealthy_nodes(tmp_path: Path) -> None:
    command = build_sbatch_command(
        tmp_path / "plan", "relaxation", [0, 1], "torch_sim", exclude="cn07,cn09"
    )

    assert "--exclude=cn07,cn09" in command


def test_build_sbatch_command_compresses_contiguous_array_indices(tmp_path: Path) -> None:
    command = build_sbatch_command(
        tmp_path / "plan", "relaxation", [0, 1, 2, 4, 6, 7], "symmetrix", array_concurrency=45
    )

    assert "--array=0-2,4,6-7%45" in command


def test_build_sbatch_command_applies_global_task_offset(tmp_path: Path) -> None:
    command = build_sbatch_command(
        tmp_path / "plan", "relaxation", [1001, 1002], "symmetrix", task_offset=1001
    )

    assert "--array=0-1%20" in command
    assert command[-1] == "1001"


def test_query_jobs_combines_squeue_and_sacct_with_active_state_priority(tmp_path: Path) -> None:
    squeue = tmp_path / "squeue"
    sacct = tmp_path / "sacct"
    write_executable(squeue, "printf '12_0|RUNNING\\n'")
    write_executable(sacct, "printf '12_0|PENDING\\n12_1|COMPLETED\\n12_1.batch|COMPLETED\\n'")

    result = query_jobs(["12"], str(squeue), str(sacct))

    assert result.states == {"12_0": "RUNNING", "12_1": "COMPLETED"}
    assert not result.errors
