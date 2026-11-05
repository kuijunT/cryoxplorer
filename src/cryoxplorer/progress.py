"""Compact, read-only terminal progress shared by local execution and status watching."""

from __future__ import annotations

import time
from collections import Counter, deque
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.progress import BarColumn, Progress, TextColumn
from rich.text import Text

from cryoxplorer.records import read_run


def progress_totals(spec: dict) -> dict[str, int | None]:
    totals = {}
    for formula in spec["formulas"]:
        total = spec.get("target_successes")
        if total is None:
            total = spec.get("max_attempts")
            if spec["mode"] == "replay":
                size = len(spec["libraries"][formula])
                total = min(total, size) if total is not None else size
        totals[formula] = total
    return totals


class ProgressDisplay:
    """Render two bars and one rotating formula; never inspect scientific artifacts."""

    def __init__(self, spec: dict, *, enabled=True, console=None, clock=time.monotonic):
        self.spec = spec
        self.totals = progress_totals(spec)
        self.key = "converged" if spec.get("target_successes") is not None else "attempted"
        self.label = "收敛进度" if self.key == "converged" else "生成进度" if spec["mode"] == "generate" else "尝试进度"
        self.console = console if console is not None else Console()
        self.enabled = enabled
        self.interactive = enabled and self.console.is_terminal and not self.console.is_dumb_terminal
        self.clock = clock
        self.begin = clock()
        self.samples = deque()
        self.last_print = None
        self.rows = []
        self.summary = ""
        self.detail = ""
        self.live = None
        self.bars = Progress(TextColumn("{task.description}"), BarColumn(), TextColumn("{task.fields[counts]}"),
                             console=self.console, auto_refresh=False)
        self.formulas_task = self.bars.add_task("公式完成", total=len(self.totals), counts=f"0/{len(self.totals)}")
        total = sum(self.totals.values()) if all(n is not None for n in self.totals.values()) else None
        self.structures_task = self.bars.add_task(self.label, total=total,
                                                 counts=f"0/{total if total is not None else '?'}")

    def __enter__(self):
        if self.interactive:
            self.live = Live(self.bars, console=self.console, auto_refresh=False, transient=False)
            self.live.start()
        return self

    def update(self, rows: list[dict], *, final=False, scheduler_errors=()):
        self.rows = rows
        current = self.clock()
        elapsed = max(0, current - self.begin)
        counts = Counter(row.get("status", "PENDING") for row in rows)
        completed = sum(row.get(self.key, 0) for row in rows)
        if self.samples and completed < self.samples[-1][1]:
            self.samples.clear()
        self.samples.append((current, completed))
        while len(self.samples) > 2 and self.samples[1][0] < current - 30:
            self.samples.popleft()
        interval = current - self.samples[0][0]
        rate = (completed - self.samples[0][1]) / interval if interval > 0 else 0
        total = self.bars.tasks[self.structures_task].total
        remaining = max(0, total - completed) if total is not None else None
        terminal = len(rows) == len(self.totals) and all(
            row.get("status") in {"DONE", "FAILED", "STOPPED"} for row in rows)
        eta = (f"约 {remaining / rate:.0f} 秒" if rate > 0 and interval >= 5 and remaining is not None
               and not terminal else "—")
        denominator = f"{total:g}" if total is not None else "?"
        fraction = f"{completed}/{denominator}"
        if total:
            fraction += f"  {100 * completed / total:.1f}%"
        self.bars.update(self.formulas_task, completed=counts["DONE"], counts=f"{counts['DONE']}/{len(self.totals)}")
        self.bars.update(self.structures_task, completed=completed, counts=fraction)
        generated = sum(row.get("generated", 0) for row in rows)
        failed = sum(row.get("failed", 0) for row in rows)
        self.summary = (f"运行 {counts['RUNNING']} · 等待 {counts['PENDING']} · "
                        f"异常 {counts['FAILED'] + counts['STOPPED'] + counts['UNKNOWN']} · "
                        f"失败尝试 {failed} · 速度 {rate:.2f} 个/秒 · 本次用时 {elapsed:.0f} 秒 · 剩余 {eta}")
        if self.spec["mode"] == "generate":
            self.summary = f"已生成 {generated} · " + self.summary
        if scheduler_errors:
            self.summary += " · 调度查询异常"
        focus = [row for row in rows if row.get("status") == "RUNNING"] or rows
        if focus:
            row = focus[int(elapsed // 5) % len(focus)]
            goal = self.totals[row["formula"]]
            reason = " ".join(str(row.get("reason", "")).split())
            activity = (f"已生成 {row.get('generated', 0)}" if self.spec["mode"] == "generate"
                        else f"已尝试 {row.get('attempted', 0)}")
            self.detail = (f"当前查看：{row['formula']}  {row.get(self.key, 0)}/{goal if goal is not None else '?'}"
                           f"  {row.get('status', 'PENDING')} · {activity}"
                           f" · 收敛 {row.get('converged', 0)} · 失败 {row.get('failed', 0)}")
            if reason:
                self.detail += f" · {reason}"
        if not self.enabled:
            return
        if self.live is not None:
            self.live.update(Group(self.bars, Text(self.summary),
                                   Text(self.detail, overflow="ellipsis", no_wrap=True)), refresh=True)
        elif final or self.last_print is None or current - self.last_print >= 30:
            self.console.print(f"公式完成 {counts['DONE']}/{len(self.totals)} · {self.label} {fraction} · "
                               f"{self.summary}", markup=False, highlight=False, soft_wrap=True)
            self.last_print = current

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
