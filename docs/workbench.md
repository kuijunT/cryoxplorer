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

## Choose a structure generation method

Follow **Environments → Structure generation → Relaxation & resources → Review**. In step 2, choose one method on the left, then enter the inputs, quantity and scientific parameters together. On [narrow screens](images/workbench-narrow-dark.png), open the method directory above the form. Available fields follow the connected agent's capabilities. Demo mode simulates general random search only.

![Symmetry site generation, conventional cell preview and parameter layout](images/workbench-symmetry-en.png)

| Category | Method | Input | Quantity |
|---|---|---|---|
| Random search | General random search | Formulas or a UTF-8 CSV with one `formula` column | Maximum attempts per system, including failed attempts |
| Random search | Symmetry site generation | Formula, target space group and formula units | Requested samples per system or task |
| Template substitution | Prototype substitution | Formula and registered prototype database | Maximum candidates retained after filtering |
| Conditional generation | Fixed element set | Elements such as `Li O` in each task, allowing different ratios | Requested samples per task |
| Conditional generation | Fixed cell composition | Full cell counts such as `Na4Cl4` for eight atoms | Requested samples per task |
| Unconditional generation | Diffusion sampling | Model profile and task ID. The model determines the elements | Requested samples per task |
| Unconditional generation | Flow sampling | Model profile and task ID. The model determines the elements | Requested samples per task |

Switching methods keeps a temporary copy of each method's parameters and count. General random search, symmetry site generation and prototype substitution share the ordinary formula list. Element sets, complete cells and unconditional inputs remain separate. Task IDs must be unique. **Replay existing candidates** selects fixed-composition inputs from another experiment. Refinement of selected converged results uses frozen inputs and a fixed count.

### Check the scientific parameters

- **General random search** supports operation counts such as `1-4` or a space group number such as `225`. Switching asks before replacing `SYMMOPS` or `SYMMNO`. Choose a crystal system if needed. Set a default minimum separation in Å before adding pair rules such as `#MINSEP=1.8 Na-Cl=2.4`. Under **More parameters**, import a UTF-8 `.cell` file or edit its source. Review complex or repeated directives in the source. Core inserts each formula and shows the first final seed during review. See the [directive manual](https://airss-docs.github.io/technical-reference/buildcell-manual/) and [examples](https://airss-docs.github.io/tutorials/examples/).
- **Symmetry site generation** starts with an example of four formula units in space group 225. For `NaCl`, expect a conventional cell of `Na4Cl4`. The initial volume and separation factors default to 1.1 and 1.0, with up to 10 internal construction attempts per sample. The generator checks compatibility with Wyckoff sites and verifies the initial space group using distance and angle tolerances of 0.01 Å and 5°. Old files that omit formula units still use one.
- **Prototype substitution** ranks prototype formulas before substitution. By default, the oxidation filter is relaxed if no match exists. Turn this off to fail the task on no match. Leave the target group blank to allow all groups. When set, the filter checks unrelaxed structures before truncation and keeps their relative order. Preparation records include exclusion counts and reasons. Strict filtering can leave no candidates.
- **Fixed element set and diffusion sampling** default to one correction per step, position SNR 0.4 and cell SNR 0.2. Set the correction count to zero to disable corrections. Guidance is specific to fixed element sets.
- **Fixed cell composition and flow sampling** default to 100 integration steps. Fixed cell composition enables coordinate annealing with slope 5. Unconditional sampling starts with annealing off and slope 0. Both start with lattice annealing off and an offset of 0 in the interval 0–1. Sampling batch size affects GPU memory and is independent of workflow chunks and relaxation batches.

### Stars, drafts and parameter templates

Select ☆ to pin a field or ★ to move it into **More parameters**. Inputs, quantity, mandatory constraints and resource selectors stay visible. **Reset layout** only changes field placement. **Reset values** restores editable scientific parameters. Each method's pins live in the client's `settings.json` and apply across experiments, templates and computing environments. Validation reveals invalid fields inside the collapsed panel.

| Action | Effect |
|---|---|
| Templates → Use copy | Load saved inputs, method, registrations, relaxation and resources. Select a destination and recheck the active environment and budget |
| Structure generation → Use template | Preview differences for the same method. Apply generation parameters and count while keeping the current systems, task IDs, registrations, relaxation and resources |
| Save draft or Configure environment | Save the current form locally. After setup, use Return to draft in Environments and validate again |

For example, applying an NaCl template to KCl keeps the current minimum separation and pair rules if the template's pairs are incompatible. Template formulas, structural blocks and unrecognized directives cannot replace the destination seed. Each template stores only the selected method. Search by method, system or legacy software keyword. A profile-only template with insufficient evidence appears under **Unresolved method**. Old input and parameter drafts return to step 2. Older resource drafts return to step 3.

Missing resources allow editing and saving drafts but block submission. GPU visibility can remain unverified on a login host. Compute-node checks require separate confirmation and allocation.

## From an empty host to a sample trial

On Linux, open **Select or install a local environment**. For SSH, open **Installation assistant** in the connection wizard, even before Core is available. Windows users run the copied Bash commands on the target Linux host. Discovery lists common environment folders without running the interpreters it finds.

1. Select only the features you need. For a small CPU example choose Core and PyXtal. Core defaults to Python 3.12 with venv and pip. MatterGen and CrystalFlow each use a separate uv environment by default. To reuse a venv or Conda environment, select the directory containing `bin/python`.
2. Choose online or offline preparation. Verify the Core and adapter wheels from the maintainer or supply a Core source tree. For offline use, stage a compatible wheelhouse including build dependencies, pinned source checkouts, inventories and weights. The CrystalFlow wheel recipe targets Linux x86_64 with Python 3.11 and CUDA 12.1. Check with the site for patched AIRSSpy commands, relaxation packages, models, Slurm and driver modules. A full clean-machine install remains unverified.
3. Review each command and run it on the target machine. Preserve environments used by active jobs. The assistant never runs these commands itself. Stop on any errors. Click **Recheck after running**, choose the Core directory containing `bin/cryox` and reconnect after upgrading Core.
4. Open **Environments → Overview by category → Register resources**. Register only trusted executables, source trees and weights. Check the preview before confirming. Registrations are appended to `.cryoxplorer/resources.json` under the computing workspace. Site settings in `agent.json` and existing YAML files are preserved. Register separate names for different weights that share an interpreter. Changes to files require a fresh preview.
5. A count of 2/5 means two generators passed at the current check level. Expand entries for files, observed versions and requirements. **Check by task** shows only requirements for your selection. Red items prevent submission. Slurm GPU visibility can remain unverified on a login host.

| Method | Registered resources and step 2 input | Key settings |
|---|---|---|
| AIRSS | Formulas or a UTF-8 CSV and a default or registered seed | NFORM, SYMMOPS, SLACK, COMPACT, VARVOL and MINSEP. Failed attempts count toward the limit |
| PyXtal | Fixed composition such as NaCl | Space group 225 and four formula units are an NaCl example. `max_count` limits construction attempts per candidate |
| TCSP | Dataset root with database, templates, embeddings, BERTOS model and vocabulary. Override paths individually if needed | `topn` selects template formulas. Set candidate truncation and metadata retention separately |
| MatterGen | Separate Python 3.10 recommended. Supply source, weights and JSON inventory. Choose unconditional or a chemical system such as Li O | Random seed and sampling batch size. Guidance is specific to chemical systems, which allow different stoichiometries |
| CrystalFlow | Separate Python 3.11 recommended. Supply source, weights and JSON inventory. Use full cell counts for CSP or unconditional DNG | Random seed, sampling batch size and ODE steps. CSP preserves Na4Cl4 |
| Relaxation | Register a trusted checkpoint for the selected backend and choose it in step 3 | Review generation and relaxation devices separately. Workflow chunks, sampling and torch_sim batches have independent controls |

Use unique task IDs and a single generator configuration per experiment. Editing a copy leaves the shared profile intact. **Configure environment** saves the incomplete form. Use **Return to draft** to resume the same step. A local draft belongs to one connection and Core directory. Validate again after returning.

| Action | Resource use |
|---|---|
| Recheck | Reads package versions, programs, registrations and paths without inference or scheduling |
| Deep check | Checks the selected interpreter, adapter, sources and file digests as applicable. May read large files and use CPU briefly. No Slurm submission |
| Check compute node | A separate confirmation shows partition, account and GRES. A short `srun` may queue and requests one CPU for up to one minute |
| Prepare one sample | Opens a separate experiment with one task and one candidate. Confirm separately before using real resources. The original draft remains available |

These controls require the agent features `diagnostics`, `registrations` and `generator_forms`. Older agents retain the original flat checks and **Input source** selector.

## Prepare Linux for real calculations

The client contains the browser assets. Remote connections use system OpenSSH. Windows users need a Linux computation host. The scientific Python environment, AIRSS, AP, relaxation software, model weights and Slurm belong on Linux. These resources are distributed separately.

In a prepared, version-specific Python 3.12+ environment with the Core dependencies already installed, install the trial wheel and check the tools. Preserve environments used by running and queued jobs.

```bash
python -m pip install --no-index --no-deps ./cryoxplorer-0.2.0+workbench.4-py3-none-any.whl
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
python -m pip download --only-binary=:all: -d wheelhouse ./cryoxplorer-0.2.0+workbench.4-py3-none-any.whl
# Offline host
python -m venv "$HOME/cryox-envs/workbench-3"
source "$HOME/cryox-envs/workbench-3/bin/activate"
python -m pip install --no-index --find-links=wheelhouse 'cryoxplorer==0.2.0+workbench.4'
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
python -m pip install --no-index --no-deps ./cryoxplorer_generators-0.1.0+workbench.2-py3-none-any.whl
python -m pip check
```

For site-managed profiles, set `runtime.python` in the model YAML to that environment's interpreter and `runtime.device` to `cuda`. Check the local model, source tree and dependency inventory. Register a matching task YAML under `profiles` with `kind` set to `task`. Recheck the connection and select the corresponding method and registered profile in step 2. For Slurm select a site-specific GPU allocation. Verify one generated crystal before requesting relaxation. Preflight checks that the installed external adapter sources match the Core wheel.

### Connect

On **local Linux**, check `command -v cryox` in the launcher terminal, or set `CRYOX_PROGRAM` to an absolute path before starting the client. Choose **Compute locally**.

For **SSH or Slurm**, choose **Connect to a server** on the welcome screen, or add a connection in **Environments**.

1. **Sign in** with an existing SSH alias, or enter the server address, username and port. An empty port uses the OpenSSH settings, usually port 22. Click **Test connection**. On first contact, independently verify the host fingerprint with your administrator in the system terminal. Stop and investigate if it changes. Enter key passphrases, passwords and verification codes only in that terminal.
2. **Choose environment**. Check the hostname and resources of the connected node. Select PATH, `~/.Structure-search` or a discovered virtual environment. Alternatively, specify an existing directory such as `~/miniconda3/envs/cryox` containing `bin/cryox`. Use only trusted environments. **Use environment** starts the agent over the same connection and checks the tools, models and workspace. If the list is empty you can still inspect the node. Prepare the Linux core as described above, then scan again. Discovery neither installs software nor runs activation scripts.
3. **Execution**. Slurm is recommended where available and required if the host enforces `slurm_only`. Save your preferred partition, account, CPU count, memory, GPU request and time limit. New experiments use those defaults. Copies and templates retain their own settings. Review the preflight results before submission.

Use **Reconnect** on the next launch. The settings icon beside a connection reopens its setup. Literal aliases are read from `~/.ssh/config` or `%USERPROFILE%\.ssh\config`. You can enter other aliases directly. OpenSSH reads your jump-host and identity settings.

Discovery uses a noninteractive Linux shell with `python3` version 3.8 or newer. If only `ssh lab-cluster 'cryox agent --check'` works, use **Connect to existing agent**. The core itself needs Python 3.12 or newer. Keep standard output free of banners. Configure any required CUDA libraries on the host.

## Read the resource report

For AIRSS with Symmetrix, see [Automatic resource allocation](automatic-computing.md) to set an experiment-wide budget, try one structure per system and interpret the recommendations.

Choose an experiment in **Experiments** and open its resource tab. Select **All systems** or click a system in the table. Hover over a chart to inspect a point. Choose 5 minutes, 30 minutes, 1 hour or the full history. **Pause updates** freezes the display. Sampling continues on the computation host. The logs tab shows the corresponding run messages.

![Simulated per-experiment CPU, memory, GPU and VRAM charts](images/workbench-resources-en.png)

- The **connected node** shows visible CPU, host memory, free disk and visible GPUs. Activity by other users can affect these values. Disk space refers to the home directory during discovery, then to the workspace. Cgroup limits appear separately. A login node with no GPUs can still submit GPU jobs.
- **Compute nodes** in the report show the hardware and limits visible to each worker. Use Slurm allocations for your job's quota. Free node resources can be shared.
- **Experiment usage** includes only verified worker processes and their descendants. CPU usage of 3.2 cores is 80% of a four-core allocation. Summed RSS can count shared pages more than once. Memory peaks use concurrent samples. Short spikes may be missed.
- **GPU usage** shows the busiest verified process's SM utilization. GPU tasks take roughly one driver reading per second within a five-second sample. Averages cover valid readings only. GPU-hours use Slurm allocations and durations. Unallocated, missing and unsupported measurements, including some MIG configurations, appear as `—`.
- **Active time** merges overlapping work across attempts, including resumes. Two systems running together for ten minutes use ten minutes of active time and twenty minutes of summed task time. Queue time merges waits and can overlap other systems' active time. Core-hours use actual CPU seconds divided by 3,600. Slurm accounting can include startup and monitoring overhead. Throughput is attempts per active hour.
- **CPU lower bounds.** A final CPU counter can fall below earlier samples, for example after a timeout. Affected systems and the experiment total show `≥` for observed core-hours and `—` for efficiency. The CSV flags `cpu_incomplete`, reports the lower bound in `cpu_core_hours_lower_bound`, and leaves actual core-hours and efficiency blank. Slurm accounting stays separate.
- **Export report CSV** includes overall and per-system results with their sources once the history has synced. The display uses local time. CSV fields use UTC, seconds, bytes, core-hours and GPU-hours. `simulated=True` marks demo data. `source=ap` indicates older calculation-stage timings. Missing values are empty. If Slurm accounting is still pending for some jobs, the total allocation and efficiency stay blank. Use the refresh button in the resource tab to check again.
- **Offline** views show the last sync time. Surviving jobs keep recording. Reconnect and open the resource tab to catch up. The most recent 30 minutes retain five-second resolution. Earlier measurements are summarized by minute. Protocol 1 remains compatible. Monitoring new jobs requires core `0.2.0+workbench.2`. Earlier runs retain only their recorded data.

## Find an experiment and its files

Select a run in **Experiments → Experiment overview → Data and files**. The copy buttons give you absolute paths. SSH and Slurm paths belong to the Linux computing host. **Download** saves a copy on your client computer. Demo data has no calculation folder.

1. In **New experiment**, name your experiment. Leave **Save location** blank to use the current workspace, usually `~/CryoXplorerProjects/`. Enter an existing absolute path, a path starting with `~/`, or a path relative to the workspace. **Browse** lets you select or create a project folder.
2. To use another drive, open **Environments → Storage locations → Add storage location**. Enter an existing directory such as `/data/username` on the computing host. Choose **Check and authorize** and verify the host and path once. Use a directory you own with no write access for other users. Symbolic links are rejected. History roots stay read-only.
3. Choosing `/data/username/Project A` and naming an experiment `Si search` creates a folder like `/data/username/Project A/Si search-a83f2c19/`. Repeated names get different IDs. Review the final path, permissions and free space. Personal quotas can be lower than filesystem free space. Preflight creates no experiment folder. Project folders explicitly created in the browser remain on disk.
4. For Slurm, **Check a compute node** in step four requests a short allocation. The check verifies that the node can read a temporary marker from the login host and has access to the selected directory. The agent removes the marker afterwards. Without this check, only the login host has been verified. Retry later if the cluster is busy.

| What you need | Where to look in **Browse files** |
| --- | --- |
| Configuration, inputs and progress | **Run records** contains `run.json`, `inputs/`, Slurm logs and per-system `worker.log`, `generation.log` and `records/` |
| Initial structures | **Structures → system → generation** contains CELL files. For task-based generators, open `tasks/` first |
| Relaxed structures and trajectories | **Structures → system → relax → backend → run ID** contains RES files, `ap.log` and retained trajectories |
| Operation and resource history | **Logs and resources** contains `events.jsonl` and `resources/` |

The read-only browser shows 100 items per page and previews the first 128 KiB of text. Use **3D** for single-structure CELL, RES and CIF files up to 8 MiB and 20,000 atoms. Raw files may include unconverged candidates. Use **Analysis** for verified rankings and batch exports. Browsers with a save picker can stream files larger than 32 MiB to disk. Other browsers may buffer the entire file. If the file changes during transfer, refresh and retry.

After reinstalling or clearing the cache, reconnect and choose **Environments → Restore experiment registrations** to recover workbench experiments, including those on custom storage. Use **Register a run** for read-only imports of command-line runs. Both the run and output directories must be in the default workspace or registered history roots.

Custom storage and file browsing require Workbench `0.1.4` and Linux core `0.2.0+workbench.3` or compatible feature support. Existing experiments keep their paths. Resume retains the original folder. Copying an experiment or loading a template lets you select a fresh destination. Keep both the default workspace's `.cryoxplorer/` index and the experiment folders in place. Retain the newer agent for these directories if rolling back.

## Run and recover an experiment

1. Choose the environment and direct or Slurm execution. Give the run a meaningful name.
2. **Structure generation**. Choose a method, inputs, quantity and parameters. Paste ordinary formulas or import a UTF-8 CSV with one `formula` column. Use **Check input** to review invalid or duplicate rows. Check the seed and registered resources.
3. Start with Si, one attempt, one worker and one thread. Use separate lines for `#NFORM=1`, `#SYMMOPS=1`, `#VARVOL=20` and `#MINSEP=1.5`. Try generation alone, then run Symmetrix with a registered model. The first compilation may take time. Force tolerance uses eV/Å and pressure uses GPa. Only torch_sim supports batching. The ASE preset uses CPU. Configure site-specific partition, account, memory, time and GPUs for Slurm. The optional **Check a compute node** action requests one CPU for up to one minute with your partition, account and GRES. It checks tool and model visibility without loading weights.
4. Review the canonical systems, first generated seed, attempt count, output directory and configuration hash. Preflight creates no run. Confirm to submit. Resume keeps frozen settings. Copy the experiment to change parameters.

### After submission

1. Use **Experiments** to inspect per-system progress, stop or resume. DONE is an execution state. CONVERGED is a scientific result. An experiment can finish without any converged structure. Check the scheduler before retrying an unknown job. Existing Slurm retry limits still apply.
2. After a disconnect, reconnect and refresh. If a submission response was lost, use **Restore experiment registrations** to find the run before creating another one. Offline numerical views reflect the last synchronized snapshot. Structure reads, live logs and verified exports need a connection. Reindexing and forgetting affect the local cache only. A damaged cache is quarantined and can be rebuilt.
3. To examine existing data choose **Register a run**. Supply the absolute directory containing `run.json` on the computing host. This read-only view supports schema 3 workflows and schema 4 task runs. Use the existing migration tools on a copy if you only have loose CELL or RES files.

### Review resources before submission

Step 3 estimates resource use. Step 4 shows the checked values and any differences. Validation starts no computation and creates no run directory. Validate again after editing the inputs. Demo uses a simulated node.

- **Tasks and attempts.** Normalizing `Si NaCl Si` gives two systems. With four workers, at most two tasks run at once. Si alone runs one task. Increase attempts in step 2 for more searches. Task mode counts distinct IDs. Replay checks the available inputs.
- **Threads and concurrency.** Standard AIRSS uses the larger of the OpenMP and MKL counts. Separate stages use the largest active requirement. Eight tasks at four logical CPUs each need 32 CPUs. With a budget of 16, reduce concurrency to four. Direct execution also respects CPU affinity and known cgroup limits. Set one worker for direct CUDA generation or relaxation.
- **Recommendations.** For direct execution, set an optional CPU limit for this run. Recommendations start with one worker without a limit. Review changes before choosing **Apply recommendations**. **Single trial** changes attempts to one per system. Choose **Restore settings** to undo the suggestions. Templates exclude display units and the personal limit. With older agents lacking `cpu_budget`, only the workbench checks this limit.
- **Chunks and time limits.** With 10 attempts per call and 600 seconds per candidate, standard AIRSS allows up to 6,000 seconds per full call and 1,800 seconds for three remaining attempts. Larger chunks can reduce launches and make progress updates and recovery coarser. A generator can set its own preparation timeout with `runtime.timeout`. Limits are submitted in seconds. Leave the cumulative limit blank to omit it. Resumed tasks retain previous active time. Slurm job limits still apply.
- **Slurm.** A blank CPU request uses the thread budget per array task. Four systems with two workers, four CPUs per task and `gpu:1` request up to eight CPUs and two GPUs at once. Array batches, queues and quotas affect actual allocation. Neither login-node readings nor the one-CPU probe limit the job.
- **After the run.** Compare concurrency and per-task requests with allocated core-hours and GPU-hours, actual CPU core-hours and sampled GPU utilization in Resource monitor and CSV. Budget columns repeat the experiment settings on each row. Do not sum them. Missing budgets and measurements remain blank. Compare queue time, active time, throughput and converged counts using the same systems, model and attempt limit.

### Symmetrix and CUDA

Check the compute node before using GPUs. If `libcudart.so` is unavailable, load a CUDA toolkit compatible with the Symmetrix backend and driver in the environment that starts the Agent. Reconnect and check again. Avoid creating links to other runtime versions. The check only tests this library name. Run a single real relaxation before scaling up. CPU execution does not need this library.

## Analyze and export

Rankings use verified converged candidates within each experiment, task and actual composition. Top N defaults to 10. ΔH is relative to the group minimum in meV/atom and includes the upper boundary. A warning identifies short or partial results. Choose **Compare** under **Experiments** to see each composition, model hash, pressure, convergence and minimum independently for each run. Check calculation conditions before interpreting differences.

AIRSS search relaxes one candidate at a time. For batched torch_sim relaxation, generate candidates first, then replay them in a new experiment. Set both **Attempts per chunk** and **Relaxation batch size** to the desired batch size. Test one candidate first. Some AP builds omit the final convergence flag from the RES. If the ranking is empty, choose **Inspect failed candidates and reasons**. A missing flag makes the record INVALID. Replay in a new run using an AP build that writes `REM ML Relax converged True` or `False`. Keep the original files intact.

The viewer uses lattice rows in Å and fractional positions. Repetition is visual only. Use **Trajectory** for saved frames. Click a chart point or move the slider to inspect up to 5,000 frames starting at zero. Volume is in Å³, stored potential energy in eV/atom and maximum atomic force in eV/Å. The energy curve does not replace the enthalpy ranking. Match up to 50 converged candidates from one group against a registered CIF or group similar structures without changing rankings. **Relax selection** freezes up to 1,000 selected converged structures in a new CELL library with provenance. Review the model, pressure and settings before starting a new run. Original results remain intact.

Choose a selection or per-group low-enthalpy results for ZIP export. Each archive contains a CSV and provenance. CELL is the initial input, RES is the available result and CIF uses the relaxed structure when available. Unavailable formats are omitted. Selection is frozen before file verification. New commits are available in a subsequent export. Verification failures abort the download.

## Logs, upgrades and rollback

In each new experiment folder on Linux, `runs/` holds control records, `outputs/` holds scientific results and `.cryoxplorer/` holds registrations and operation logs. The browser downloads exports. **Logs** reads the most recent 64 KiB per source, then appends new bytes. Filter operation events by UTC date and level, or search raw logs by text. Inspect raw logs for sensitive text before sharing them. **Settings** previews a diagnostic report filtered by experiment, severity and date. Client diagnostics rotate at approximately 10 MB and expire after 30 days.

User data lives in `$XDG_DATA_HOME/cryoxplorer` or `~/.local/share/cryoxplorer` on Linux, and `%LOCALAPPDATA%\CryoXplorer` on Windows. Exit the client and back up this folder before upgrading. Extract the new client separately. Keep the old client, verify restored templates and run a small case. Install the new Core in its own environment and keep old environments until previous jobs finish. To roll back, stop the new client, restore the backup, launch the previous client and choose a compatible Core. If the protocol differs, use offline cached results until versions match. Preserve the original scientific directories.
