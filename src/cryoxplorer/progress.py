"""Read-only progress views for random generation and finite candidate preparation."""

from __future__ import annotations

import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.progress import BarColumn, Progress, TextColumn
from rich.spinner import Spinner
from rich.text import Text

from cryoxplorer.identity import execution_ids, identity_field
from cryoxplorer.records import read_run, structure_limit

ACTIVITIES = {
    "preparing_candidates": "正在准备候选",
    "checking_candidates": "正在校验冻结候选",
    "ready_candidates": "候选已准备完成",
    "committing_candidates": "正在提交结构记录",
    "generating": "正在随机生成（批次结束后更新计数）",
    "searching": "正在生成并弛豫（批次结束后更新计数）",
    "relaxing": "正在弛豫（批次结束后更新计数）",
}


def _prepares_candidates(spec):
    return spec["mode"] != "replay" and (spec.get("generation_kind") == "candidates" or spec.get("generator") == "tcsp")


def progress_totals(spec: dict) -> dict[str, int | None]:
    totals = {}
    for formula in execution_ids(spec):
        if spec["mode"] == "replay":
            limit = structure_limit(spec)
            size = len(spec["libraries"][formula])
            total = min(limit, size) if limit is not None else size
        elif _prepares_candidates(spec):
            total = None  # A requested retention cap is not the result of a template search.
        else:
            total = spec.get("target_successes") or structure_limit(spec)
        totals[formula] = total
    return totals


def _known_total(totals: dict[str, int | None]) -> int | None:
    """Sum totals only when every entry is known; otherwise the total is indeterminate."""
    values = [value for value in totals.values() if value is not None]
    return sum(values) if len(values) == len(totals) else None


class ProgressDisplay:
    """Share Rich widgets and counters; render only observable work, never inspect science artifacts."""

    def __init__(self, spec: dict, *, enabled=True, console=None, clock=time.monotonic, wall_clock=time.time):
        self.spec = spec
        self.identity = identity_field(spec)
        self.unit = "任务" if "tasks" in spec else "公式"
        self.tcsp = _prepares_candidates(spec)
        self.finite = self.tcsp or spec["mode"] == "replay"
        self.totals = progress_totals(spec)
        self.key = "converged" if spec.get("target_successes") is not None and not self.finite else "attempted"
        self.label = (
            ("结构提交进度" if spec["mode"] == "generate" else "弛豫处理进度")
            if self.finite
            else ("历史收敛目标" if self.key == "converged" else "AIRSS 尝试进度")
        )
        self.console = console if console is not None else Console()
        self.enabled = enabled
        self.interactive = enabled and self.console.is_terminal and not self.console.is_dumb_terminal
        self.clock, self.wall_clock = clock, wall_clock
        self.begin = clock()
        self.samples = deque()
        self.last_print = None
        self.last_view = None
        self.rows = []
        self.summary = self.detail = self.fraction = ""
        self.active = False
        self.live = None
        self.spinner = Spinner("dots")
        self.bars = Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            TextColumn("{task.fields[counts]}"),
            console=self.console,
            auto_refresh=False,
        )
        self.formulas_task = self.bars.add_task(
            self.unit + "已结束", total=len(self.totals), counts=f"0/{len(self.totals)}"
        )
        total = _known_total(self.totals)
        self.structures_task = self.bars.add_task(
            self.label, total=total, visible=not self.tcsp, counts="" if total is None else f"0/{total}"
        )

    def __enter__(self):
        if self.interactive:
            self.live = Live(self.bars, console=self.console, auto_refresh=False, transient=False)
            self.live.start()
        return self

    def _detail(self, row, elapsed):
        status = row.get("status", "PENDING")
        parts = [f"当前查看：{row[self.identity]}", status]
        activity = row.get("activity")
        activity = activity if isinstance(activity, dict) else {}
        name = activity.get("name")
        name = name if isinstance(name, str) else None
        goal = self.totals[row[self.identity]]
        if status == "RUNNING":
            title = ACTIVITIES.get(name or "", "运行中（阶段信息未上报）")
            parts.append((self.spec.get("generator", "tcsp").upper() + " " if self.tcsp else "") + title)
            if self.tcsp and (goal is None or name in {"preparing_candidates", "checking_candidates"}):
                topn = self.spec.get("generator_config", {}).get("topn")
                if topn is not None:
                    parts.append(f"topn={topn}")
            size = activity.get("batch_size")
            if isinstance(size, int) and not isinstance(size, bool) and size > 0:
                parts.append(f"本批计划处理 {size} 个")
            try:
                started = datetime.fromisoformat(activity["started_at"])
                if started.tzinfo is None:
                    raise ValueError("Missing timezone")
                duration = max(0, self.wall_clock() - started.timestamp())
                parts.append(f"阶段用时 {duration:.0f} 秒")
            except (KeyError, ValueError, TypeError, OverflowError, OSError):
                parts.append(f"本次观察 {elapsed:.0f} 秒")
        elif status == "PENDING":
            parts.append("等待调度" if row.get("scheduler_state") else "等待执行")
        if not self.tcsp or goal is not None:
            if self.finite:
                action = "已提交" if self.spec["mode"] == "generate" else "已处理"
                parts.append(f"{action} {row.get('attempted', 0)}" + (f"/{goal}" if goal is not None else ""))
            else:
                parts.append(f"已尝试 {row.get('attempted', 0)}")
                if self.spec["mode"] == "generate":
                    parts.append(f"已生成 {row.get('generated', 0)}")
            if self.spec["mode"] != "generate":
                parts.append(f"收敛 {row.get('converged', 0)} · 失败 {row.get('failed', 0)}")
        reason = " ".join(str(row.get("reason", "")).split())
        if reason:
            parts.append(reason)
        return " · ".join(parts)

    def update(self, rows: list[dict], *, final=False, scheduler_errors=()):
        rows = [
            {**row, "status": row["display_status"]}
            if row.get("display_status") in ("DONE", "FAILED", "STOPPED")
            else row
            for row in rows
        ]
        self.rows = rows
        if self.finite:
            for row in rows:
                available = row.get("candidate_count")
                if isinstance(available, int) and not isinstance(available, bool) and available >= 0:
                    limit = structure_limit(self.spec)
                    self.totals[row[self.identity]] = available if limit is None else min(limit, available)
        current = self.clock()
        elapsed = max(0, current - self.begin)
        counts = Counter(row.get("status", "PENDING") for row in rows)
        ended = counts["DONE"] + counts["FAILED"] + counts["STOPPED"]
        running = [row for row in rows if row.get("status") == "RUNNING"]
        preparing = [
            row
            for row in running
            if self.tcsp
            and (
                self.totals[row[self.identity]] is None
                or isinstance(row.get("activity"), dict)
                and row["activity"].get("name") in ("preparing_candidates", "checking_candidates")
            )
        ]
        total = _known_total(self.totals)
        show_count = total is not None and not preparing
        completed = sum(row.get(self.key, 0) for row in rows)
        self.fraction = f"{completed}/{total:g}" if show_count else ""
        if show_count and total:
            self.fraction += f"  {100 * completed / total:.1f}%"
        self.bars.update(self.formulas_task, completed=ended, counts=f"{ended}/{len(self.totals)}")
        self.bars.update(self.structures_task, completed=completed, visible=show_count, counts=self.fraction)
        if total is not None:
            self.bars.update(self.structures_task, total=total)
        if self.samples and completed < self.samples[-1][1]:
            self.samples.clear()
        self.samples.append((current, completed))
        while len(self.samples) > 2 and self.samples[1][0] < current - 30:
            self.samples.popleft()
        interval = current - self.samples[0][0]
        rate = (completed - self.samples[0][1]) / interval if interval > 0 else 0
        terminal = len(rows) == len(self.totals) and ended == len(rows)
        self.summary = (
            f"正常结束 {counts['DONE']} · 运行 {counts['RUNNING']} · 等待 {counts['PENDING']}"
            f" · 失败 {counts['FAILED']} · 停止 {counts['STOPPED']} · 状态未知 {counts['UNKNOWN']}"
        )
        failed = sum(row.get("failed", 0) for row in rows)
        generated = sum(row.get("generated", 0) for row in rows)
        if self.finite:
            if self.tcsp:
                known = sum(value is not None for value in self.totals.values())
                self.summary += f" · 候选数量已确定 {known}/{len(self.totals)} 个{self.unit}"
            if any(value is not None for value in self.totals.values()) or completed:
                action = "已提交" if self.spec["mode"] == "generate" else "已处理"
                self.summary += f" · {action} {sum(row.get('attempted', 0) for row in rows)}"
                if self.spec["mode"] != "generate":
                    self.summary += f" · 收敛 {sum(row.get('converged', 0) for row in rows)} · 失败候选 {failed}"
        elif self.spec["mode"] == "generate":
            self.summary += f" · 已生成 {generated} · 生成失败 {failed}"
        else:
            # Each committed non-generation-failure has its initial candidate; convergence is separate.
            if all(isinstance(row.get("statuses"), dict) or not row.get("attempted", 0) for row in rows):
                generation_failed = sum(
                    row["statuses"].get("GENERATION_FAILED", 0) for row in rows if isinstance(row.get("statuses"), dict)
                )
                built = sum(row.get("attempted", 0) for row in rows) - generation_failed
                self.summary += f" · 已生成候选 {built} · 生成失败 {generation_failed}"
                self.summary += f" · 未收敛/无效 {max(0, failed - generation_failed)}"
            else:
                self.summary += f" · 失败记录 {failed}"
            self.summary += f" · 收敛 {sum(row.get('converged', 0) for row in rows)}"
        if show_count:
            speed = f"{rate:.2f}" if rate >= 0.01 else "<0.01"
            if rate > 0:
                self.summary += f" · 处理速度 {speed} 个/秒"
            elif not terminal and not final:
                self.summary += " · 等待新结果"
            if rate > 0 and interval >= 5 and not terminal and total is not None:
                self.summary += f" · 估计剩余 {max(0, total - completed) / rate:.0f} 秒"
        self.summary += f" · 本次用时 {elapsed:.0f} 秒"
        if scheduler_errors:
            self.summary += " · 调度查询异常"
        focus = preparing or running or rows
        row = focus[int(elapsed // 5) % len(focus)] if focus else None
        self.detail = self._detail(row, elapsed) if row else ""
        self.active = bool(row and row.get("status") == "RUNNING" and not final)
        self.spinner.text = Text(self.detail)
        view = (
            (
                row.get("status"),
                (row.get("activity") or {}).get("name") if isinstance(row.get("activity"), dict) else None,
                show_count,
                ended,
            )
            if row
            else None
        )
        if not self.enabled:
            return
        if self.live is not None:
            self.live.update(
                Group(self.bars, self.spinner if self.active else Text(self.detail), Text(self.summary)), refresh=True
            )
        elif final or self.last_print is None or view != self.last_view or current - self.last_print >= 30:
            counter = f" · {self.label} {self.fraction}" if show_count else ""
            self.console.print(
                f"{self.unit}已结束 {ended}/{len(self.totals)}{counter} · {self.detail} · {self.summary}",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )
            self.last_print = current
            self.last_view = view

    def __exit__(self, *_):
        if self.live is not None:
            self.live.stop()


def watch_status(root: Path, *, no_progress=False, squeue="squeue", sacct="sacct") -> int:
    """Observe existing workers; Ctrl-C only exits this observer, never signals the run."""
    from cryoxplorer.slurm.status import status

    root = root.expanduser().resolve()
    manifest = read_run(root)
    state = None
    scheduler_cache = {}
    with ProgressDisplay(manifest["spec"], enabled=not no_progress) as display:
        try:
            while True:
                state = status(root, squeue=squeue, sacct=sacct, scheduler_cache=scheduler_cache)
                rows = state["tasks"]
                done = all(row["status"] in {"DONE", "FAILED", "STOPPED"} for row in rows)
                display.update(rows, final=done, scheduler_errors=state["scheduler_errors"])
                if done:
                    return 0 if all(row["status"] == "DONE" for row in rows) else 1
                time.sleep(1)
        except KeyboardInterrupt:
            if state is not None:
                display.update(state["tasks"], final=True, scheduler_errors=state["scheduler_errors"])
            return 130
