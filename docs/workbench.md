# Using the CryoXplorer workbench

[中文教程](workbench.zh-CN.md) · [Agent configuration example](agent.example.json)

## Open the offline client

1. Obtain the archive for your platform and the SHA256SUMS file from a trusted channel. Compare its digest using `sha256sum filename` on Linux or `Get-FileHash filename -Algorithm SHA256` in Windows PowerShell.
2. Extract the entire archive. For the Windows x64 desktop package (`windows-desktop`), double-click **CryoXplorer.exe**. Keep the adjacent `_runtime` directory in place. Create a shortcut to launch it from your desktop. The window requires the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) and the .NET Framework. Version 4.8 or later is recommended.
3. For browser mode, run `./CryoXplorer` on Linux x86-64 or double-click `CryoXplorer.cmd` on Windows. The desktop package also provides `CryoXplorer-Browser.cmd`. Keep the terminal open. If needed, copy the complete private URL printed in the terminal into a browser on this computer. Never share this URL.
4. Select **EN** in the top right. Choose **Connect to a server** or, on Linux, **Compute locally**. The client remembers your selection. **Explore demo mode** uses offline synthetic experiments, structures, energies and resource charts for training. It never submits real jobs.
5. Close the desktop window to exit. In browser mode use Ctrl+C in the launcher terminal. The two modes share your user data, so exit one before starting the other. Submitted Slurm jobs continue running. Remote sites can have their own logout policies for direct jobs.

On the Windows desktop, enter SSH passwords or verification codes only in the system terminal. If the login prompt is missing, close the application and double-click `CryoXplorer-SSH.cmd`. It opens the same window with a persistent authentication terminal.

![Demo workbench with recent experiments, a structure preview and linked plots](images/workbench-en.png)

### Navigate the workbench

- Use the moon or sun in the top right to switch between [dark mode](images/workbench-dark-zh.png) and light mode. The client remembers your theme and language. Both controls are also in **Settings**.
- Collapse the sidebar using the top left button to give wide tables more room. Use the same button to open the navigation menu on a narrow screen.
- Press **Ctrl + K** or click **Search experiments**. Enter a name, formula, ID or method in the current environment. Use the arrow keys and **Enter** to open an experiment, or **Esc** to return to the current form.
- Focus a 3D view with **Tab**. Use the arrow keys to rotate, **+** and **−** to zoom and **0** to reset. The legend identifies each element. Sphere sizes are illustrative.

### Try a search

Choose **Explore demo mode**, then **New experiment**. Enter a name, paste `Si NaCl Si`, set 8 attempts per system and check the duplicate row. Accept the tutorial seed and review the total of 16. Start the demo. In **Experiments**, stop and resume the run, open its logs or make a copy. In **Analysis**, select a system, change Top N, click a candidate and choose **View**. Drag to rotate and scroll to zoom. Rendering requires WebGL.

## Prepare Linux for real calculations

The client contains the browser assets. Remote connections use system OpenSSH. Windows users need a Linux computation host. The scientific Python environment, AIRSS, AP, relaxation software, model weights and Slurm belong on Linux. These resources are distributed separately.

In a prepared, version-specific Python 3.12+ environment with the Core dependencies already installed, install the trial wheel and check the tools. Preserve environments used by running and queued jobs.

```bash
python -m pip install --no-index --no-deps ./cryoxplorer-0.2.0+workbench.2-py3-none-any.whl
python -m pip check
cryox --version
cryox agent --check
command -v buildcell
ap run search --help
ap run relax --help
```

For a fresh offline environment, first prepare compatible wheels on a connected Linux machine with the same architecture and Python version. Transfer the wheelhouse and your approved scientific resources to the offline host. The commands below cover Core and its base dependencies. Obtain compatible AP, buildcell, Symmetrix, MACE, generator resources and models separately. The project's patched AIRSSpy may differ from upstream packages.

```bash
# Connected host
python -m pip download --only-binary=:all: -d wheelhouse ./cryoxplorer-0.2.0+workbench.2-py3-none-any.whl
# Offline host
python -m venv "$HOME/cryox-envs/workbench-2"
source "$HOME/cryox-envs/workbench-2/bin/activate"
python -m pip install --no-index --find-links=wheelhouse 'cryoxplorer==0.2.0+workbench.2'
cryox agent --check
```

### Register resources on the computing host

Copy [agent.example.json](agent.example.json) to `~/.config/cryoxplorer/agent.json`. Adjust the paths and remove unused registrations. This small example enables direct computation on a personal Linux machine.

```json
{
  "workspace": "~/CryoXplorerProjects",
  "models": {"MACE": "~/models/mace.model"},
  "supervisor": "auto",
  "slurm_only": false
}
```

- Run `chmod 600 ~/.config/cryoxplorer/agent.json`. Use a private workspace owned by your account and absolute or home-relative paths without symlinks. A host-side `CRYOX_AGENT_CONFIG` may select another trusted configuration.
- On a cluster login host set `slurm_only` to `true`. The automatic supervisor checks user systemd and lingering. The session supervisor starts a detached process. Test a short job across a real logout before relying on it. Use Slurm at sites that terminate processes on logout.
- Register trusted historical roots in `history`. Both control and output directories must be inside allowed roots. Register local reference CIFs under `references`.
- A `formula` profile points to a generator YAML. A `task` profile points to task YAML. Use these for PyXtal, TCSP, CrystalFlow and MatterGen in their supported modes. Choose **Recheck** to launch a fresh agent after editing configuration. SSH may request authentication again. Blueprints and scientific assets remain on the computing host.
- Check the version, tools and available models with `cryox agent --check`. Check element coverage and run a small example before submitting a large search.

### Optional MatterGen and CrystalFlow integration

AIRSS users can skip this step. Use a separate, prepared environment for each external model. Preserve earlier environments for jobs already submitted. Install the small adapter wheel in each new **generator environment**. Model weights, upstream code, CUDA and the complete scientific dependencies are supplied separately.

```bash
python -m pip install --no-index --no-deps ./cryoxplorer_generators-0.1.0+workbench.1-py3-none-any.whl
python -m pip check
```

Set `runtime.python` in the model YAML to that environment's interpreter and `runtime.device` to `cuda`. Check the local model, source tree and dependency inventory. Register a matching task YAML under `profiles` with `kind` set to `task`. Recheck the connection and select the profile under **Input source** in the second step. For Slurm select a site-specific GPU allocation. Verify one generated crystal before requesting relaxation. Preflight checks that the installed external adapter sources match the Core wheel.

### Connect

On **local Linux**, check `command -v cryox` in the launcher terminal, or set `CRYOX_PROGRAM` to an absolute path before starting the client. Choose **Compute locally**.

For **SSH or Slurm**, choose **Connect to a server** on the welcome screen, or add a connection in **Environments**.

1. **Sign in** with an existing SSH alias, or enter the server address, username and port. An empty port uses the OpenSSH settings, usually port 22. Click **Test connection**. On first contact, independently verify the host fingerprint with your administrator in the system terminal. Stop and investigate if it changes. Enter key passphrases, passwords and verification codes only in that terminal.
2. **Choose environment**. Check the hostname and resources of the connected node. Select PATH, `~/.Structure-search` or a discovered virtual environment. Alternatively, specify an existing directory such as `~/miniconda3/envs/cryox` containing `bin/cryox`. Use only trusted environments. **Use environment** starts the agent over the same connection and checks the tools, models and workspace. If the list is empty you can still inspect the node. Prepare the Linux core as described above, then scan again. Discovery neither installs software nor runs activation scripts.
3. **Execution**. Slurm is recommended where available and required if the host enforces `slurm_only`. Save your preferred partition, account, CPU count, memory, GPU request and time limit. New experiments use those defaults. Copies and templates retain their own settings. Review the preflight results before submission.

Use **Reconnect** on the next launch. The settings icon beside a connection reopens its setup. Literal aliases are read from `~/.ssh/config` or `%USERPROFILE%\.ssh\config`. You can enter other aliases directly. OpenSSH reads your jump-host and identity settings.

Discovery uses a noninteractive Linux shell with `python3` version 3.8 or newer. If only `ssh lab-cluster 'cryox agent --check'` works, use **Connect to existing agent**. The core itself needs Python 3.12 or newer. Keep standard output free of banners. Configure any required CUDA libraries on the host.

## Read the resource report

Choose an experiment in **Experiments** and open its resource tab. Select **All systems** or click a system in the table. Hover over a chart to inspect a point. Choose 5 minutes, 30 minutes, 1 hour or the full history. **Pause updates** freezes the display. Sampling continues on the computation host. The logs tab shows the corresponding run messages.

![Simulated per-experiment CPU, memory, GPU and VRAM charts](images/workbench-resources-en.png)

- The **connected node** shows visible CPU, host memory, free disk and visible GPUs. Activity by other users can affect these values. Disk space refers to the home directory during discovery, then to the workspace. Cgroup limits appear separately. A login node with no GPUs can still submit GPU jobs.
- **Compute nodes** in the report show the hardware and limits visible to each worker. Use Slurm allocations for your job's quota. Free node resources can be shared.
- **Experiment usage** includes only verified worker processes and their descendants. CPU usage of 3.2 cores is 80% of a four-core allocation. Summed RSS can count shared pages more than once. Memory peaks use concurrent samples. Short spikes may be missed.
- **GPU usage** shows the busiest verified process's SM utilization. GPU tasks take roughly one driver reading per second within a five-second sample. Averages cover valid readings only. GPU-hours use Slurm allocations and durations. Unallocated, missing and unsupported measurements, including some MIG configurations, appear as `—`.
- **Active time** merges overlapping work across attempts, including resumes. Two systems running together for ten minutes use ten minutes of active time and twenty minutes of summed task time. Queue time merges waits and can overlap other systems' active time. Core-hours use actual CPU seconds divided by 3,600. Slurm accounting can include startup and monitoring overhead. Throughput is attempts per active hour.
- **Export report CSV** includes overall and per-system results with their sources once the history has synced. The display uses local time. CSV fields use UTC, seconds, bytes, core-hours and GPU-hours. `simulated=True` marks demo data. `source=ap` indicates older calculation-stage timings. Missing values are empty. If Slurm accounting is still pending for some jobs, the total allocation and efficiency stay blank. Use the refresh button in the resource tab to check again.
- **Offline** views show the last sync time. Surviving jobs keep recording. Reconnect and open the resource tab to catch up. The most recent 30 minutes retain five-second resolution. Earlier measurements are summarized by minute. Protocol 1 remains compatible. Monitoring new jobs requires core `0.2.0+workbench.2`. Earlier runs retain only their recorded data.

## Run and recover an experiment

1. Choose the environment and direct or Slurm execution. Give the run a meaningful name.
2. Paste formulas, enter them individually or import a UTF-8 CSV with one `formula` column. The client reads this column only. Review invalid rows and canonical formulas. The shared attempt limit includes failed attempts.
3. Use the shared AIRSS template or a registered generation profile. Unknown and repeated directives are preserved in the seed source. Check their meaning before submission. The Core injects each formula. Save a template to reuse parameters.
4. Start with Si, one attempt, one worker and one thread. Use separate lines for `#NFORM=1`, `#SYMMOPS=1`, `#VARVOL=20` and `#MINSEP=1.5`. Try generation alone, then run Symmetrix with a registered model. The first compilation may take time. Force tolerance uses eV/Å and pressure uses GPa. Only torch_sim supports batching. The ASE preset uses CPU. Configure site-specific partition, account, memory, time and GPUs for Slurm. The optional **Check a compute node** action requests one CPU for up to one minute with your partition, account and GRES. It checks tool and model visibility without loading weights.
5. Review the canonical systems, first generated seed, attempt count, output directory and configuration hash. Preflight creates no run. Confirm to submit. Resume keeps frozen settings. Copy the experiment to change parameters.
6. Use **Experiments** to inspect per-system progress, stop or resume. DONE is an execution state. CONVERGED is a scientific result. An experiment can finish without any converged structure. Check the scheduler before retrying an unknown job. Existing Slurm retry limits still apply.
7. After a disconnect, reconnect and refresh. If a submission response was lost, use **Restore experiment registrations** to find the run before creating another one. Offline numerical views reflect the last synchronized snapshot. Structure reads, live logs and verified exports need a connection. Reindexing and forgetting affect the local cache only. A damaged cache is quarantined and can be rebuilt.
8. To examine existing data choose **Register a run**. Supply the absolute directory containing `run.json` on the computing host. This read-only view supports schema 3 workflows and schema 4 task runs. Use the existing migration tools on a copy if you only have loose CELL or RES files.

### Symmetrix and CUDA

Check the compute node before using GPUs. If `libcudart.so` is unavailable, load a CUDA toolkit compatible with the Symmetrix backend and driver in the environment that starts the Agent. Reconnect and check again. Avoid creating links to other runtime versions. The check only tests this library name. Run a single real relaxation before scaling up. CPU execution does not need this library.

## Analyze and export

Rankings use verified converged candidates within each experiment, task and actual composition. Top N defaults to 10. ΔH is relative to the group minimum in meV/atom and includes the upper boundary. A warning identifies short or partial results. Choose **Compare** under **Experiments** to see each composition, model hash, pressure, convergence and minimum independently for each run. Check calculation conditions before interpreting differences.

AIRSS search relaxes one candidate at a time. For batched torch_sim relaxation, generate candidates first, then replay them in a new experiment. Set both **Attempts per chunk** and **Relaxation batch size** to the desired batch size. Test one candidate first. Some AP builds omit the final convergence flag from the RES. If the ranking is empty, choose **Inspect failed candidates and reasons**. A missing flag makes the record INVALID. Replay in a new run using an AP build that writes `REM ML Relax converged True` or `False`. Keep the original files intact.

The viewer uses lattice rows in Å and fractional positions. Repetition is visual only. Use **Trajectory** for saved frames. Click a chart point or move the slider to inspect up to 5,000 frames starting at zero. Volume is in Å³, stored potential energy in eV/atom and maximum atomic force in eV/Å. The energy curve does not replace the enthalpy ranking. Match up to 50 converged candidates from one group against a registered CIF or group similar structures without changing rankings. **Relax selection** freezes up to 1,000 selected converged structures in a new CELL library with provenance. Review the model, pressure and settings before starting a new run. Original results remain intact.

Choose a selection or per-group low-enthalpy results for ZIP export. Each archive contains a CSV and provenance. CELL is the initial input, RES is the available result and CIF uses the relaxed structure when available. Unavailable formats are omitted. Selection is frozen before file verification. New commits are available in a subsequent export. Verification failures abort the download.

## Logs, upgrades and rollback

On Linux, `runs/` holds control records, `outputs/` holds scientific results and `.cryoxplorer/` holds registrations and operation logs. The browser downloads exports. **Logs** reads the most recent 64 KiB per source, then appends new bytes. Filter operation events by UTC date and level, or search raw logs by text. Inspect raw logs for sensitive text before sharing them. **Settings** previews a diagnostic report filtered by experiment, severity and date. Client diagnostics rotate at approximately 10 MB and expire after 30 days.

User data lives in `$XDG_DATA_HOME/cryoxplorer` or `~/.local/share/cryoxplorer` on Linux, and `%LOCALAPPDATA%\CryoXplorer` on Windows. Exit the client and back up this folder before upgrading. Extract the new client separately. Keep the old client, verify restored templates and run a small case. Install the new Core in its own environment and keep old environments until previous jobs finish. To roll back, stop the new client, restore the backup, launch the previous client and choose a compatible Core. If the protocol differs, use offline cached results until versions match. Preserve the original scientific directories.
