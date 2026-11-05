import os
import shutil

import pytest

from cryoxplorer.execution import LocalCpuSlots


@pytest.fixture
def permitted_cpus(monkeypatch):
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {2, 4, 8, 10, 12, 14, 16, 18})
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/taskset")


def test_slots_respect_noncontiguous_cpu_set_and_thread_limit(permitted_cpus):
    pool = LocalCpuSlots(task_count=10, max_workers=20, threads=3)

    assert pool.worker_count == 2
    assert [slot.cpus for slot in pool.slots] == [(2, 4, 8), (10, 12, 14)]
    assert set(pool.slots[0].cpus).isdisjoint(pool.slots[1].cpus)


def test_auto_threads_divides_cpus_by_actual_task_count(permitted_cpus):
    pool = LocalCpuSlots(task_count=3, max_workers=20, threads=1, auto_threads=True)

    assert pool.worker_count == 3
    assert pool.threads == 2
    assert [slot.cpus for slot in pool.slots] == [(2, 4), (8, 10), (12, 14)]


def test_auto_threads_respects_explicit_minimum_thread_budget(permitted_cpus):
    pool = LocalCpuSlots(task_count=10, max_workers=20, threads=3, auto_threads=True)

    assert pool.worker_count == 2
    assert pool.threads == 4


def test_slot_is_released_after_exception(permitted_cpus):
    pool = LocalCpuSlots(task_count=1, max_workers=20, threads=1)
    with pytest.raises(RuntimeError):
        with pool.acquire() as slot:
            raise RuntimeError("task failed")

    with pool.acquire() as reused:
        assert reused is slot


def test_rejects_excess_threads_and_missing_taskset(permitted_cpus, monkeypatch):
    with pytest.raises(ValueError, match="仅允许使用 8"):
        LocalCpuSlots(task_count=2, max_workers=2, threads=9)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="taskset"):
        LocalCpuSlots(task_count=2, max_workers=2, threads=1)


def test_slot_replaces_global_placement_lists(permitted_cpus):
    slot = LocalCpuSlots(task_count=1, max_workers=1, threads=1).slots[0]
    environment = {"OMP_PLACES": "{0}", "GOMP_CPU_AFFINITY": "0", "KMP_AFFINITY": "explicit"}

    slot.apply_environment(environment)

    assert environment == {"OMP_PLACES": "threads"}
    assert slot.wrap_command(["ap", "run", "relax"]) == [
        "/usr/bin/taskset", "--cpu-list", "2", "ap", "run", "relax"
    ]
