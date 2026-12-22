"""Read Slurm partition, GPU and user association metadata without allocating resources."""

import os
import pwd
import re
import subprocess
from collections import defaultdict

_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
_GPU = re.compile(r"gpu(?::([a-zA-Z0-9_.-]+))?:([1-9]\d{0,5})")


def _read(command: list[str], warning: str, warnings: set[str]) -> list[str]:
    """Keep independent partial results. Command errors can contain private site details."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False)
        if not result.returncode and result.stdout.strip():
            return result.stdout.strip().splitlines()
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        pass
    warnings.add(warning)
    return []


def _accounts(warnings: set[str]) -> tuple[str | None, dict[str, set[str]]]:
    """Restrict accounting queries to the effective Linux user and local cluster."""
    try:
        user = pwd.getpwuid(os.geteuid()).pw_name
    except (KeyError, OSError):
        warnings.update(("accounts", "default_account"))
        return None, {}
    if not re.fullmatch(r"[\w.@-]+", user) or user.startswith("-"):
        warnings.update(("accounts", "default_account"))
        return None, {}
    default = None
    accounts: dict[str, set[str]] = defaultdict(set)
    command = ["sacctmgr", "-nP", "show"]
    for line in _read([*command, "user", user, "format=User,DefaultAccount"], "default_account", warnings):
        fields = line.split("|")
        if len(fields) >= 2 and fields[0] == user and _NAME.fullmatch(fields[1]):
            default = fields[1]
    rows = _read(
        [*command, "associations", "where", f"user={user}", "format=Cluster,Account,Partition"], "accounts", warnings
    )
    clusters = {row.split("|")[0] for row in rows}
    if len(clusters) > 1:
        clusters = {
            row.split("=", 1)[1].strip()
            for row in _read(["scontrol", "show", "config"], "accounts", warnings)
            if re.match(r"^\s*ClusterName\s*=", row)
        }
    for row in rows:
        fields = row.split("|")
        if len(fields) < 3 or not _NAME.fullmatch(fields[1]) or (fields[2] and not _NAME.fullmatch(fields[2])):
            warnings.add("incomplete")
        elif fields[0] in clusters:
            accounts[fields[1]].add(fields[2])
    if not accounts:
        warnings.add("accounts")
    if not default:
        warnings.add("default_account")
    return default, accounts


def _partition(name: str) -> dict:
    return {"name": name, "state": "unknown", "nodes": None, "gpu_nodes": None, "max_gpus": None, "gpus": {}}


def _add_nodes(partition: dict, count: int, gres: str, warnings: set[str]) -> None:
    """Accumulate each node group once even when multiple GPU models share a node."""
    partition["nodes"] = (partition["nodes"] or 0) + count
    devices: dict[str, int] = defaultdict(int)
    # CPU/socket bindings such as (S:0,1) are not separate resources.
    for item in re.sub(r"\([^)]*\)", "", gres).split(","):
        if item.partition(":")[0] != "gpu":
            continue
        match = _GPU.fullmatch(item)
        if not match:
            warnings.add("incomplete")
            partition["incomplete"] = True
            continue
        devices[match[1] or ""] += int(match[2])
    partition["gpu_nodes"] = (partition["gpu_nodes"] or 0) + (count if devices else 0)
    partition["max_gpus"] = max(partition["max_gpus"] or 0, sum(devices.values()))
    for model, number in devices.items():
        if model:
            partition["gpus"][model] = max(number, partition["gpus"].get(model, 0))


def discover_slurm() -> dict:
    """Return visible resources and per-node GPU maxima, never free capacity or guaranteed access."""
    warnings: set[str] = set()
    partitions: dict[str, dict] = {}
    default = None
    for line in _read(["sinfo", "-h", "-e", "-o", "%P|%a|%D|%G"], "gpu_inventory", warnings):
        fields = line.split("|")
        name = fields[0].removesuffix("*")
        if len(fields) != 4 or not _NAME.fullmatch(name) or not re.fullmatch(r"\d{1,9}", fields[2]):
            warnings.add("incomplete")
            continue
        if fields[0].endswith("*"):
            default = name
        partition = partitions.setdefault(name, _partition(name))
        partition["state"] = fields[1].lower()
        _add_nodes(partition, int(fields[2]), fields[3], warnings)

    default_account, associations = _accounts(warnings)
    limits = {}
    for line in _read(["scontrol", "-o", "show", "partition"], "partitions", warnings):
        row = dict(item.split("=", 1) for item in line.split() if "=" in item)
        name = row.get("PartitionName", "")
        if not _NAME.fullmatch(name):
            warnings.add("incomplete")
            continue
        if name not in partitions and row.get("Hidden") == "YES":
            continue
        partition = partitions.setdefault(name, _partition(name))
        if row.get("Default") == "YES":
            default = name
        if "State" in row:
            partition["state"] = row["State"].lower()
        if re.fullmatch(r"\d{1,9}", row.get("TotalNodes", "")):
            total = int(row["TotalNodes"])
            if partition["nodes"] is not None and partition["nodes"] != total:
                warnings.add("incomplete")
                partition["incomplete"] = True
            partition["nodes"] = total
        limits[name] = row

    for name, partition in partitions.items():
        row = limits.get(name, {})
        allowed = row.get("AllowAccounts", "ALL").split(",")
        denied = row.get("DenyAccounts", "").split(",")
        partition["accounts"] = (
            sorted(
                account
                for account, names in associations.items()
                if ("" in names or name in names) and ("ALL" in allowed or account in allowed) and account not in denied
            )
            if associations
            else None
        )
        if partition.pop("incomplete", False):
            partition["gpu_nodes"] = partition["max_gpus"] = None
    return {
        "partitions": list(partitions.values()),
        "default_partition": default,
        "accounts": sorted(set(associations) | ({default_account} if default_account else set())),
        "default_account": default_account,
        "warnings": sorted(warnings),
    }
