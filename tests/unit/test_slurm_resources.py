"""Read-only Slurm inventory and per-partition GPU capabilities."""

import subprocess
from types import SimpleNamespace

import pytest

from cryoxplorer.agent.service import Agent
from cryoxplorer.agent.slurm_resources import discover_slurm


@pytest.fixture
def replies(monkeypatch):
    # Grouped rows reproduce the mixed and heterogeneous nodes of a multi-partition site.
    sample = {
        "sinfo": """normal*|up|1|gpu:4080:1(S:1)
normal*|up|2|gpu:a4500:1(S:1)
normal*|up|10|(null)
gpu|up|1|gpu:5090:4(S:0-1)
gpu|up|1|gpu:a5000:2,gpu:a5000nvlink:2
gpu|up|1|gpu:a6000:2(S:0,1),gpu:4090:4(S:0),gpu:pro6000:1(S:1)
gpu|up|2|gpu:5090:8(S:0-1)
extra|up|2|gpu:5090:4(S:0-1)""",
        "scontrol": """PartitionName=normal Default=YES State=UP TotalNodes=13 AllowAccounts=ALL
PartitionName=gpu Default=NO State=UP TotalNodes=5 AllowAccounts=ALL
PartitionName=extra Default=NO State=UP TotalNodes=2 AllowAccounts=lab
PartitionName=closed Default=NO State=DOWN TotalNodes=2 DenyAccounts=lab""",
        "user": "tester|project\n",
        "associations": "cluster|project||\ncluster|lab|extra|\ncluster|lab|gpu|\n",
    }

    def run(args, **kwargs):
        assert 0 < kwargs["timeout"] <= 5
        assert kwargs.get("shell", False) is False
        assert args[0] in {"sinfo", "scontrol", "sacctmgr"}
        if args[0] == "sacctmgr":
            assert "user=tester" in args or "tester" in args
            key = args[3]
        elif args == ["scontrol", "show", "config"]:
            key = "config"
        else:
            key = args[0]
        result = sample[key]
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(returncode=int(result is None), stdout=result, stderr="private error")

    monkeypatch.setattr("cryoxplorer.agent.slurm_resources.pwd.getpwuid", lambda _: SimpleNamespace(pw_name="tester"))
    monkeypatch.setattr(subprocess, "run", run)
    return sample


def test_resources_grouped_by_partition_and_account(replies):
    info = discover_slurm()
    assert info["default_partition"] == "normal" and info["default_account"] == "project"
    assert info["accounts"] == ["lab", "project"]
    parts = {p["name"]: p for p in info["partitions"]}
    assert parts["normal"]["nodes"] == 13 and parts["normal"]["gpu_nodes"] == 3
    assert parts["gpu"]["nodes"] == parts["gpu"]["gpu_nodes"] == 5
    assert parts["gpu"]["gpus"] == {"4090": 4, "5090": 8, "a5000": 2, "a5000nvlink": 2, "a6000": 2, "pro6000": 1}
    assert parts["gpu"]["max_gpus"] == 8
    assert parts["extra"]["accounts"] == ["lab"]
    assert parts["normal"]["accounts"] == ["project"]
    assert parts["closed"]["state"] == "down" and parts["closed"]["gpu_nodes"] is None
    assert not info["warnings"]


def test_partial_results_are_not_guessed(replies):
    replies["sinfo"] = "compute*|up|3|gpu:2,license:1\ncpu|down|3|(null)\nbad;id|up|3|gpu:h100:4"
    replies["user"] = None
    replies["associations"] = PermissionError()
    replies["scontrol"] = subprocess.TimeoutExpired("scontrol", 3)
    info = discover_slurm()
    assert info["accounts"] == [] and info["default_account"] is None
    assert info["default_partition"] == "compute"
    assert set(info["warnings"]) == {"partitions", "accounts", "default_account", "incomplete"}
    assert "private" not in str(info)
    parts = {p["name"]: p for p in info["partitions"]}
    assert set(parts) == {"cpu", "compute"}
    assert parts["cpu"]["gpu_nodes"] == 0
    assert parts["compute"]["max_gpus"] == 2 and parts["compute"]["gpus"] == {}
    assert parts["compute"]["accounts"] is None


def test_scontrol_without_sinfo_and_unavailable_cluster(replies):
    replies["sinfo"] = FileNotFoundError()
    info = discover_slurm()
    assert info["warnings"] == ["gpu_inventory"]
    assert info["default_partition"] == "normal"
    assert all(p["gpu_nodes"] is None for p in info["partitions"])
    replies.update(dict.fromkeys(replies, ""))
    info = discover_slurm()
    assert not info["partitions"] and not info["accounts"]
    assert info["default_partition"] is None and info["warnings"]


def test_readonly_dispatch_disallows_custom_queries(replies, tmp_path):
    from cryoxplorer.agent.resources import Resources

    agent = Agent(Resources(tmp_path))
    response = agent.handle("slurm_resources", {})
    assert isinstance(response, dict) and response["default_partition"] == "normal"
    with pytest.raises(ValueError):
        agent.handle("slurm_resources", {"user": "other"})


def test_account_associations_do_not_cross_clusters(replies):
    replies["associations"] += "remote|foreign||\n"
    replies["config"] = "ClusterName           = cluster\n"
    info = discover_slurm()
    assert info["accounts"] == ["lab", "project"]
    replies["config"] = None
    info = discover_slurm()
    assert info["accounts"] == ["project"]
    assert "accounts" in info["warnings"]
    assert all(p["accounts"] is None for p in info["partitions"])


def test_identity_unavailable_keeps_partitions_and_no_gpu_guess(replies, monkeypatch):
    def missing_user(uid):
        raise KeyError(uid)

    monkeypatch.setattr("cryoxplorer.agent.slurm_resources.pwd.getpwuid", missing_user)
    replies["sinfo"] = "gpu|up|2|gpu:bad:count\ncpu*|up|4|(null)"
    replies["scontrol"] = None
    info = discover_slurm()
    gpu, cpu = info["partitions"]
    assert gpu["gpu_nodes"] is None and gpu["max_gpus"] is None
    assert cpu["gpu_nodes"] == cpu["max_gpus"] == 0
    assert info["accounts"] == [] and info["default_account"] is None
    assert set(info["warnings"]) == {"incomplete", "accounts", "default_account", "partitions"}


def test_reconcile_stale_totals_hidden_partitions_and_malformed_metadata(replies):
    replies["scontrol"] = (
        "PartitionName=gpu State=UP TotalNodes=6\nPartitionName=private Hidden=YES\nPartitionName=bad/name"
    )
    replies["associations"] += "cluster|in valid|gpu\n"
    info = discover_slurm()
    assert info["warnings"] == ["incomplete"]
    assert "private" not in str(info)
    partition = next(p for p in info["partitions"] if p["name"] == "gpu")
    assert partition["nodes"] == 6 and "5090" in partition["gpus"]
    assert partition["max_gpus"] is partition["gpu_nodes"] is None


def test_unsupported_login_name_skips_account_commands(replies, monkeypatch):
    monkeypatch.setattr("cryoxplorer.agent.slurm_resources.pwd.getpwuid", lambda _: SimpleNamespace(pw_name="-bad"))
    info = discover_slurm()
    assert info["accounts"] == []
    assert info["warnings"] == ["accounts", "default_account"]
