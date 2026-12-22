# Automatic resource allocation

[简体中文](automatic-computing.zh-CN.md) · [Back to the workbench guide](workbench.md)

## Start a search

For 1,000 Si candidates on up to four CPU cores, choose AIRSS in **New experiment**. Enter Si and 1,000 attempts. In **Relaxation**, enable Symmetrix, choose a registered MACE model and select CPU. In **Compute resources**, select **Automatic** and enter **4** for the CPU budget. This limit covers every system and process in this experiment.

| Goal | Action |
|---|---|
| Get started quickly | Skip calibration and review the settings. Try a small search first on a new machine. |
| Compare settings for a large campaign | Choose **Start calibration**. Adjust the shared time limit if needed. This uses real computing resources. |
| Keep a fixed number of threads and attempts per batch | Leave **Manual** selected. |

After calibration choose **Review with recommendations**. Review the model, output location and proposed allocation, then choose **Confirm and submit**. Editing and validating the form do not start calibration. Choose direct execution only on a Linux host where you may run computations. Use the Slurm environment on a cluster login node.

Automatic settings require a matching client, interface and compute agent. They support AIRSS searches and fixed candidate replay with Symmetrix. Demo runs, generation alone, other methods and older agents retain manual operation. If the switch is unavailable, check your method, relaxation, model and connected agent. In a development checkout run `npm run build` in `frontend/` after UI changes and restart the client. Update the compute environment on the remote host as well.

## What calibration measures

For each system the agent prepares one initial CELL, warms the caches and replays that same structure on 1, 2 and 4 threads within the CPU budget. GPU calibration uses one card and varies the number of supporting CPU threads. All systems share the same time limit, even in a 100-system experiment. Preparation, warm-up and comparisons count against the limit. The agent reserves a small margin for shutdown. Slurm queue time is separate. Actual billed time can include startup, cleanup and scheduler rounding.

The agent checks the input and model hashes, precision, initial and final energy, forces, stress, enthalpy and convergence. It recommends settings for throughput within your budget. Where spare cores permit, a faster single-structure setting can shorten the wait for the first result. A single measurement may be noisy, particularly for structures of different sizes.

- The default is 10 minutes. The interface accepts 1–1,440 whole minutes. Completed comparisons remain useful when time runs out. Unmeasured systems start with one thread. Trial candidates stay out of the search, ranking and export.
- To repeat the measurements, uncheck **Reuse matching measurements**. Model, settings, hardware and resource changes invalidate the corresponding profile.
- Save the draft or copy the calibration ID before leaving. Recover it by ID in the same environment after reconnecting. Cancel the trial separately from the experiment. Detaching an ID leaves the remote job alone.
- After changing inputs, repeat calibration or skip it. Only comparable warm runs with consistent endpoint data and convergence can support a recommendation.

## Understand the allocation

The planner gives different systems priority before dividing large searches into independent processes. Each process owns its own attempt interval and logs. The CPU budget counts logical CPUs. Direct execution considers CPU affinity, available memory and cgroup limits. Slurm requests memory and time per array element. Some partitions reserve extra CPUs for high memory requests. If the memory request exceeds the CPU budget, review the model's memory requirements before requesting less memory or more cores.

GPU execution uses one visible card by default. In the workbench choose a Slurm partition, then a specific GPU model. Automatic optimization fixes the count at one per array element. Set the overall GPU budget separately. For the CLI or advanced manual entry, the final 1 in `gpu:4090:1` means one card per array element.

**Experimental Slurm multi-GPU execution is disabled by default.** For controlled validation, set `MATCSG_EXPERIMENTAL_MULTI_GPU=1` in the submitting CLI or Agent environment and reconnect. Enter the total card limit separately, up to the CPU budget. Each element queues independently and can run on another node with the same card type. All nodes must share the run directory. Additional workers only speed up the search when the cluster schedules them concurrently. Unset the variable to restore the single-card limit for new experiments. Existing plans stay unchanged. Direct execution supports one card.

## Follow the experiment

Expand **Recent timings by atom count** to inspect up to five recent warm batches per worker. Only batches with a uniform atom count contribute to that size's mean. Mixed sizes count toward overall throughput. Priority attempts, retries, compilation and interruptions are logged separately. Resource CSV files list the shared trial cost and first result times once on the ALL row.

Experiment details and the resource report show calibration costs, worker counts, current threads and batch sizes, cache hits and compilations. The client opens the first converged structure after integrity checks and indexing. Submission and availability timestamps can differ due to polling, network latency, indexing and machine clock offsets.

- Keep the experiment details visible to check for the first verified result more frequently during the first minute. Closing or hiding the page leaves the calculation running. Reopen it to sync again.
- The first available process tries up to three candidates one at a time. Other processes start in batches. Batch sizes adapt to elapsed time, failures, memory and remaining work. Short tails and holes can shrink a batch.
- Select the performance log and process to see individual decisions. Throughput and remaining time use recent completed warm batches. Insufficient data gives an empty estimate. The estimate excludes future queue time.
- Overlapping active intervals count once for elapsed time. The report tracks CPU core-hours and GPU-hours separately. Completion refers to attempts. Rankings use verified, converged results.
- After a stop or time limit, resume the original experiment to verify completed records and fill gaps. Preserve the files and inspect the logs if the model changed, an artifact is damaged or an orphaned output exists.

## Command line

Use `--auto-optimize` with a positive `--cpu-budget`. Repeat `--formula` or pass one `--csv` per run. Omit `--workers`, `--chunk-size`, `--omp-threads`, `--mkl-threads`, `--auto-threads` and `--cpus-per-task` so the planner can allocate resources. Omit `--workers` when resuming an automatic run, too.

**Preview first.** Append `--dry-run` to either automatic command below to inspect concurrency and resource budgets. No run is created and no trial starts, even with `--calibrate`. Remove `--dry-run` and repeat `run` to start. A manual `run --dry-run` creates a control directory that you start with `resume`.

Use a prepared Linux environment with AIRSS, AP, Symmetrix and a compatible model. Replace the example paths.

```bash
matcsg run --formula Si --num-structures 1000 \
  --backend symmetrix --model ~/models/MACE.model --device cpu \
  --auto-optimize --cpu-budget 4 --calibrate --calibration-time 600
```

Omit `--calibrate --calibration-time 600` to start directly. Use `--calibration-time` only for a new trial. Its range is 1–86400 seconds, with a default of 600 seconds excluding time in the queue.

```bash
matcsg run --formula Si --num-structures 1000 \
  --backend symmetrix --model ~/models/MACE.model --device cuda \
  --auto-optimize --cpu-budget 4 --gpu-budget 1 \
  --executor slurm --partition gpu --gres gpu:4090:1 \
  --mem 5G --time 01:00:00 --activate-script ~/matcsg/activate.sh
```

Use a partition, account, resource type and activation script valid for your site. Save the printed trial ID and control directory. Within the same workspace, use `--calibration-id <32-hex-digits>` in place of `--calibrate` for an existing completed trial. Ctrl+C attempts cancellation while the CLI waits. Check a run with `matcsg status <run-directory> --json`. Resume a direct run with `matcsg resume <run-directory>`. Supply the original scheduler options for Slurm. The device, shard boundaries and budgets remain fixed.

After disconnecting, query the original trial on the submitting host. Replace `ID` with the 32-digit hexadecimal ID and `ROOT` with the parent of `.matcsg` in the printed calibration path. Omit `--workspace ROOT` if that is the current directory.

```bash
matcsg calibration status ID --workspace ROOT
matcsg calibration results ID --workspace ROOT
```

To stop this trial, use `matcsg calibration cancel ID --workspace ROOT`, then check its status again. These commands never start a search. If the original `matcsg run` process was still waiting, check for an existing submission before starting another search.

## Cache and validation limits

The per-user model cache uses `$XDG_CACHE_HOME/matcsg` or `~/.cache/matcsg`. Set `MATCSG_CACHE_DIR` to a private directory you own with mode 0700 and no symlink components. Failed cache validation falls back to an isolated conversion. Executable JIT artifacts stay private to the node. Manual runs keep their existing cache handling. A custom AP or different dependency versions may lack cache diagnostics or complete comparison data.

The isolated AIRSSpy tests of calculator reuse, trajectory handling and explicit Kokkos shutdown remain separate from production.
