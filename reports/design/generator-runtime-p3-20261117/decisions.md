# P3 stage A: source gaps and reference decisions

Inspected the actual P2 worktree before research. Baseline: historical 508 cases / 504 passed / 4 skipped.
Local source: ap.command/execute hard-code Core Python, RelaxationConfig.environment and candidate_timeout;
execution.execute_local and slurm.execution.submit budget only relaxation threads/device. generation.worker
already writes a verified prepared.json; frozen/Records and outer 15s deadline already solve recovery.
TCSP BERTOS currently uses CPU tensors/model by default. No scientific algorithm change is required.

| Need | Existing implementation / concrete gap | Reference examined | Choice / reason |
| --- | --- | --- | --- |
| CPU | LocalCpuSlots already partitions logical CPU affinity; generation threads are inherited from relaxation. | Submitit local/slurm resource parameters; ASE BaseProfile.run argv/cwd/log exchange. | Keep slot allocator; reserve maximum stage thread budget and build separate generation environment. No physical-core claim. |
| GPU | Relaxation has its own device checks; generator visibility/resource request is missing. | Submitit visible_gpus and Slurm GPU request fields. | Add generation device/visibility validation; serial local GPU tasks, Slurm requires GPU gres for either stage. No GPU lease/scheduler. |
| External Python | prepare uses sys.executable -m Core.worker, impossible with a Core-free environment. | Submitit Slurm python parameter; quacc optional dependency isolation. | Default unchanged; optional interpreter + explicitly registered external module, tiny stdlib-only file bridge. No pickle/RPC/framework adoption. |
| Slurm | Existing arrays/status/retry/locks are adequate; allocation ignores generation. | Submitit cpus_per_task/gres translation. | Only expand existing allocation checks; no split jobs or new executor. |
| Cancellation/resume | AP owns sessions, TERM then 5s KILL; local outer first-cancel 15s deadline; frozen/Records authoritative. Orphan external descendants after leader exit need cleanup. | Submitit signal forwarding; Custodian nonzero return/termination and optional checkpoints. | Extend AP group cleanup for external generation, retain deadline and single freeze/commit recovery. Reject second checkpoint/retry system. |

Read-only reference evidence, accessed 2026-11-17 (upstream main/master, not a pinned local checkout):
- [quacc optional dependencies FAQ](https://quantum-accelerators.github.io/quacc/about/faq.html): optional recipes; keep existing optional TCSP deps, add none.
- [Submitit local.py](https://github.com/facebookincubator/submitit/blob/main/submitit/local/local.py): controller signal forwarding and subprocess logs; existing CryoX mechanism retained.
- [Submitit slurm.py](https://github.com/facebookincubator/submitit/blob/main/submitit/slurm/slurm.py): explicit CPU/GPU/optional Python parameters; borrow validation boundaries, not job serialization.
- [Custodian](https://github.com/materialsproject/custodian/blob/master/src/custodian/custodian.py): monitored exit/termination and separate checkpoint machinery; no reuse of that machinery.
- [ASE genericfileio](https://gitlab.com/ase/ase/-/blob/master/ase/calculators/genericfileio.py): web view only returned Loading; inspected installed ASE 3.26.0 BaseProfile.run locally instead (argv/cwd/env/files). Keep CELL exchange; no Calculator requirement.
- [atomate2 official overview](https://materialsproject.github.io/atomate2/): reviewed high-level jobs/flows/results separation only; no jobflow/database/DAG adoption or source-level claim.
No third-party source is copied and no new library is installed. Hence no added license/dependency burden.

Minimal implementation: one generation runtime helper, one standalone bridge; extend common config loader,
registry optional external-module declaration, existing preparation finalizer/AP supervisor, local/Slurm budgets.
Keep workflow loop/Records/schema/science unchanged except preflight integration. One optional runtime YAML block;
no new runtime manager class, environment installer, scheduler or recovery store. External support is finite-candidate
only; AIRSS combined seed/search keeps its coupled AP path. Explicit incompatible overrides must be rejected.

Validation: stage resource contracts; real no-pip temporary venv with no Core installed, same delivery/freeze
contract; fake success/error/dependency/timeout/TERM-ignoring descendants; resource mocks/dry-run; P0/P1/P2 full
suite and additional cancellation/recovery checks. Real CUDA, models and Slurm remain unvalidated.
