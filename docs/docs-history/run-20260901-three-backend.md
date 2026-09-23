# 2026-09-01 CSPbenchmark L1 three-backend run

## Scope

- Input: `data/benchmark/CSPbenchmark/csv/L1.csv`
- Selected formulas: `GaCo`, `ScCu`, `DyPd`, `DyCu` (the first four rows; all are two-atom cubic L1 systems)
- Candidate count: 100 structures per formula
- Backends: `torch_sim`, `ase`, `symmetrix`
- Concurrency target: 50 structures per backend at once
- Parameters: shard size 2 and array concurrency 25 for every backend; torch-sim batch size 2; one CPU per array task
- Environment: `/home/taokuijun/.Structure-search`
- Structures root: `/home/taokuijun/airss-benchmark/data/airss_structures`

## Installation log

The supplied `symmetrix-private-streamed-edge.zip` contains commit archive marker
`68a073ce2115beef96820bd4085551c363ead6f3`, but zip archives do not include git submodule contents. The archive therefore
unpacked to about 193 KiB with empty dependency directories. The `.gitmodules` file was compared with the complete previous
Symmetrix source archive and all six dependency URLs matched. The missing dependency directories were populated from that
local archive, while all Symmetrix and libsymmetrix application sources remain those supplied by the new zip.

The replacement is built as a fresh portable x86-64-v3 OpenMP CPU installation. Build, import, native extension, runtime
diagnostics, binary hash, and model validation results are appended below after execution.

The wheel build and replacement succeeded. Wheel SHA-256:
`6d817cf3fed4ef87d53f5bb7b2c0ca68a9f6b226709bacfe1aa7fa82efbeb180`. The installed native extension is
`/home/taokuijun/.Structure-search/lib/python3.12/site-packages/symmetrix/symmetrix.cpython-312-x86_64-linux-gnu.so`,
SHA-256 `044488400c58ace8209c5a408ada815ddb366772679fb63a63461013f1625414`.

The first strict `symmetrix doctor --json` invocation used the shell default of 64 OpenMP threads. It formed the requested
64-worker team and every worker participated, but its instantaneous affinity sample observed only 63 distinct CPUs, so the
diagnostic returned an error for `worker_cpu_participation`. Runtime ownership, duplicate-runtime detection, runtime hash,
worker IDs, and OpenBLAS selection all passed. The production tasks use one CPU and one OpenMP thread. Repeating the strict
diagnostic with `OMP_NUM_THREADS=1`, `KOKKOS_NUM_THREADS=1`, and BLAS thread limits of 1 passed every check with `status: ok`.
The build reports GNU 14.2.0, Kokkos OpenMP, x86-64-v3, and the expected libgomp SHA-256
`f5b99d61b5873e071c9ba55dbe9554e76641d6f619e7004c70f6e55502031de9`.

The first model-parity command incorrectly used `ref_seed.cell`, which is an AIRSS directive template without lattice or
positions. ASE raised `ValueError: Cell file must contain at least one between LATTICE_ABC and LATTICE_CART`. A concrete
two-atom periodic Si input was added as `data/model/validation-si.cell`, and the parity validation was rerun with that input.
The rerun succeeded. Absolute differences between MACE and the installed Symmetrix were `1.5337080288890803e-05 eV`
for total energy (`7.668540144445402e-06 eV/atom`), `3.180583083128852e-04 eV/angstrom` for the maximum force
component, and `5.836508316398037e-06 eV/angstrom^3` for the maximum stress component. This completes the installation
gate before any three-backend plan or job is started.

## Execution log

Old `data/airss_structures` results (77 MiB; formulas `BePd2`, `GaCo`, `Li2CuSn`, and `LiGaSi`) were removed before this run.
Generation, Slurm submission IDs, status transitions, errors, corrections, and final output counts are appended below.

Plan `97d0b1eb056e21e1` submitted generation array job `555121` with four tasks. Slurm placed every task on `cn07`.
After about six minutes, no `.locks`, `.staging`, or candidate output existed. `sstat` showed only 7--10 seconds of sampled
CPU and about 21 MiB RSS per task; final accounting reported zero CPU. Logs stopped immediately before the Python worker.
The array was cancelled to avoid further idle allocation.

Startup probes `555127` and `555128` isolated the failure to `cn07`: `/usr/bin/python3` started normally, while
`/home/taokuijun/.Structure-search/bin/python`, including a `python -S` invocation that skips site initialization, stalled
and hit the probe timeout. This excludes AIRSS, `buildcell`, the generation lock, and Symmetrix import as the direct cause.
Probe `555127` failed with timeout exit 124 and `555128` was cancelled after the fault was established. All subsequent
generation and relaxation submissions exclude `cn07`. The unchanged four-row input was snapshotted under a retry filename
to produce a new immutable plan rather than altering the failed plan history.

Retry plan `3db69d240de6eee8` submitted generation job `555129` with `cn07` excluded. All four tasks ran on `cn06`, completed
in seconds, and atomically published exactly 100 generated and 100 original cells for each formula (400 candidates total).

The first all-backend submission partially succeeded: ASE job `555134` and Symmetrix job `555135` were accepted, while
torch-sim was rejected with `AssocMaxSubmitJobLimit` after the first 400 array elements consumed the account submission
allowance. ASE produced valid results. Symmetrix produced zero valid results, so job `555135` was cancelled before more
resources were consumed. A Slurm debug reproduction (`555383`) exposed the suppressed exception:
`symmetrix.calculator._JitRequiredError: Execution JIT is unavailable: the JIT cache filesystem does not support atomic
no-replace rename`. The new streamed-edge `auto` mode selected native direct JIT, whose publication contract is unsupported
by the shared home NFS.

`build_relaxation_environment` now sets `SYMMETRIX_JIT_CACHE` to the node-local
`/tmp/taokuijun-airss-symmetrix-cache/execution-jit` for Symmetrix Slurm tasks. Persistent source, logs, model extraction
cache, and results remain below `/home/taokuijun`; only rebuildable JIT artifacts use node-local temporary storage. Generated
job scripts also honor each backend's planned `omp_num_threads` instead of inheriting a cluster-enforced CPU allocation
minimum. Related relaxation and Slurm tests passed (22 tests). Slurm validation job `555385` then relaxed the same two DyCu
candidates successfully, producing 2/2 results in 23 seconds with about 1.25 GiB peak RSS.

Recovery plan `891d65b08c963c62` reused the completed generation and ASE outputs. Symmetrix job `555386` ran with 25
two-structure shards concurrently and completed all 200 array elements. Torch-sim job `555586` was submitted after the QOS
array allowance was released; it used the same 25-by-2 concurrency and also completed all 200 elements. Both excluded
`cn07`. The final plan state is generation 4/4 succeeded and every backend 4/4 succeeded.

Final validation found a cross-node NFS visibility race in two top-level summaries: all 100 result files and all 50 complete
shard summaries existed, while the last aggregation snapshot had observed only 96 results. The shard finalizer now retries
the result scan for up to five seconds when every shard is complete but root results are temporarily missing. After
reconciliation, every formula/backend combination reports `COMPLETE`, 100 outputs, 50 completed shards, and success rate
1.0. The regression suite for relaxation runner, Slurm worker, and status passed (21 tests).

| Formula | Backend | CPU core-hours | Peak RSS (MiB) |
| --- | --- | ---: | ---: |
| GaCo | torch_sim | 0.446805 | 1542.520 |
| GaCo | ase | 0.225751 | 1158.910 |
| GaCo | symmetrix | 0.260591 | 1590.695 |
| ScCu | torch_sim | 0.378254 | 1498.289 |
| ScCu | ase | 0.197886 | 1165.941 |
| ScCu | symmetrix | 0.259607 | 1592.652 |
| DyPd | torch_sim | 0.393730 | 1441.027 |
| DyPd | ase | 0.217723 | 1149.379 |
| DyPd | symmetrix | 0.258043 | 1590.488 |
| DyCu | torch_sim | 0.399210 | 1452.250 |
| DyCu | ase | 0.207182 | 1156.555 |
| DyCu | symmetrix | 0.261067 | 1592.492 |
