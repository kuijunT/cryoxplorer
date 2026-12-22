# Using the MATCSG workbench

[中文教程](workbench.zh-CN.md) · [Agent configuration example](agent.example.json)

Screenshots show MATCSG 1.0.0 with demo experiments and resource charts. Generator profiles, composition groups and Slurm settings use example data. Your connected host determines the available models, partitions and accounts.

## Open the offline client

1. Obtain the archive for your platform and the SHA256SUMS file from a trusted channel. Compare its digest using `sha256sum filename` on Linux or `Get-FileHash filename -Algorithm SHA256` in Windows PowerShell.
2. Extract the entire archive. In the extracted Windows x64 desktop folder (`windows-desktop`), double-click **MATCSG.exe**. Keep the adjacent `_runtime` directory in place. Create a shortcut to launch it from your desktop. The window requires the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) and the .NET Framework. Version 4.8 or later is recommended.
3. For browser mode, run `./MATCSG` on Linux x86-64 or double-click `MATCSG.cmd` on Windows. The desktop package also provides `MATCSG-Browser.cmd`. Keep the terminal open. If needed, copy the complete private URL printed in the terminal into a browser on this computer. Never share this URL.
4. Select **EN** in the top right. Choose **Connect to a server** or, on Linux, **Compute locally**. The client remembers your selection. **Explore demo mode** uses offline synthetic experiments, structures, energies and resource charts for training. It never submits real jobs.
5. Close the desktop window to exit. In browser mode use Ctrl+C in the launcher terminal. The two modes share your user data, so exit one before starting the other. Submitted Slurm jobs continue running. Remote sites can have their own logout policies for direct jobs.

On Windows desktop, sign in through the native SSH dialog. If your OpenSSH installation needs a terminal, exit and double-click `MATCSG-SSH.cmd`.

![Demo workbench with recent experiments, a structure preview and linked plots](images/workbench-en.png)

### Navigate the workbench

After you configure an environment, the workbench opens on **Overview**. Check progress, inspect a structure or select an experiment. The top bar shows the current environment. **Running** and **Recent experiments** in the sidebar show runs from that environment only. Running experiments appear once. Select one to return to the tab and candidate you last viewed.

- Use the moon or sun in the top right to switch between [dark mode](images/workbench-dark-zh.png) and light mode. The client remembers your theme and language. Both controls are also in **Settings**.
- Collapse the sidebar using the top left button to give wide tables more room. Use the same button to open the navigation menu on a narrow screen.
- Press **Ctrl + K** or click **Search experiments**. Enter a name, formula, ID or method in the current environment. Use the arrow keys and **Enter** to open an experiment, or **Esc** to return to the current form.
- Focus a 3D view with **Tab**. Use the arrow keys to rotate, **+** and **−** to zoom and **0** to reset. The legend identifies each element. Sphere sizes are illustrative.

### Try a search

Choose **Explore demo mode**, then **New experiment**. Enter a name, paste `Si NaCl Si` and set 8 attempts per system. Choose **Check input** to see the duplicate. Keep the tutorial seed, click **Check & preview** and verify the two systems and 16 attempts. Choose **Start demo**. In **All experiments**, stop and resume the run, open its logs or make a copy. In **Analysis**, select a system, change Top N, click a candidate and choose **View**. Drag to rotate and scroll to zoom. Rendering requires WebGL.

## Manage experiments and open a run

Each submission creates one named experiment. For example, submit NaCl, KCl and LiCl together as “Halide survey” to get one row in the list. Click **All experiments** to browse the current environment. Search by name, system, ID or method, filter by status and sort by creation time, name or attempt count. Choose **Templates** in the sidebar to open your saved templates.

In **Environments**, **Shared settings** covers local and SSH connections, storage, node resources, execution defaults and registration recovery. **Structure search** covers generator and relaxation model setup, dependency checks and trials. Use **Settings** for language, theme, connection preferences and client diagnostics.

Click the experiment name to open **Experiment overview** on the first visit. It shows progress, tasks, configuration and run status. The title dropdown switches experiments. Navigate the tabs with the arrow keys, Home and End. **Analysis** shows ranked candidates and plots. **Structures** compares initial and relaxed cells and retained frames. **Resources** shows usage. **Calculation logs** helps diagnose failures. **Data & files** provides raw files and versions. When you open a run from **All experiments**, use the back link at the top to restore your filters, order and scroll position.

The local client remembers the tab, task, composition, candidate, filters and page for each experiment in its environment. **Structures** also retains the trajectory frame, plotted property, unit cell display and repeat count. The task, attempt and record checksum locate a candidate after reindexing. Let synchronization finish. If the candidate disappears, the client explains why and returns to the composition or the overview. Disconnecting preserves the selection. Reconnect and refresh to resume online reads.

### Find a composition within a task

- For ordinary formula searches choose the system directly on the left. For independent tasks select the task at the top, for example `Fe-O`, then select Fe₂O₃ on the left. A single task has a fixed label. On a narrow screen open **Composition** to see the list.
- Unconditional generation groups structures by actual composition. Type `Fe2O3` or `Fe₂O₃`, sort by formula or count and page through groups. Fe₂O₃ and Fe₄O₆ have the same reduced formula. The table retains atom counts of 5 and 10 respectively. Each task ranks its own candidates.
- A generation-only run shows attempts in order. Select successful candidates of one composition and use **Replay selection** to freeze the initial cells for a new relaxation. Review the settings before submitting. **Unclassified** shows attempts and failure reasons when no composition could be determined.

![Illustrative unconditional samples grouped by actual composition](images/workbench-compositions-en.png)

### Recycle, restore or permanently delete

1. Use **⋯ → Move to recycle bin** on a row or in the experiment header. For a batch, select rows and verify the names and count. Only finished, stopped or failed experiments with known task states are eligible. Resolve pending, active or unknown work and scheduler errors first.
2. The local bin hides experiments from lists, totals, search and replay sources. It retains the index, viewing position and all computing files. It never empties automatically. Open **All experiments → Recycle bin** to restore one or several entries. Recovering registrations keeps recycled entries in the bin. Other computers have their own local lists.
3. **Permanently delete computation files** is available only in the bin, one experiment at a time. Check the host, name, full ID and directory online. Type the exact name and choose **Delete permanently**. This permanently removes the experiment records, structures, logs and results from the computing host. The agent checks ownership, configuration, direct processes, all scheduler jobs and dependent experiments. It never cancels jobs automatically. Read-only imports, demo data and shared or unverifiable directories are ineligible.
4. Each preview expires after two minutes. Request another preview if necessary. After an interruption reconnect and choose **Check deletion status**. If deletion never started, restore or confirm again. If cleanup started, verify the original directory again to resume. Avoid moving, recreating or manually clearing the directory. The client retains its registration and index until the agent acknowledges success. A small operation record remains on the computing host.

**Reindex** rebuilds the local cache. **Forget locally** removes the local registration, index and saved viewing position while leaving server files intact. Use the bin for routine organization.

## Choose a structure generation method

**Generate one candidate.** On a Linux host with PyXtal, open **New experiment** and name it `NaCl-225`. Choose **PyXtal · Symmetry site generation**, enter `NaCl` as the formula and set **Requested samples per system** to `1`. Check space group 225 and four formula units in **Generation parameters**. In **Relaxation**, turn off **Relax generated structures** if a registered model enabled it by default. Review **Compute resources** and **Save location**, then click **Check & preview**. Review the request and choose **Confirm and submit**. Once the experiment finishes, inspect the generated structure in **Analysis**.

Choose **New experiment** and name the experiment. Open the **Generation method** menu to select an algorithm and mode. Enter formulas or tasks, quantity and any model or target conditions for that method. Available fields follow the connected agent's capabilities. Demo mode simulates general random search only.

The form summarizes your settings. Open **Generation parameters** for scientific controls, **Relaxation** for the backend and model, **Compute resources** for direct or Slurm execution, and **Save location** for the project folder. Each change updates the summary. One panel opens at a time. Choose **Done** or press **Esc** to close it and keep your edits. On [narrow screens](images/workbench-narrow-dark.png), the panel overlays the form and fills the screen on phones.

Click **Check & preview**. Fix any highlighted fields. Successful preflight opens a separate review page. Choose **Back to edit** to make changes and check again. Only **Confirm and submit** submits the experiment.

![AIRSS generation parameters beside the experiment settings](images/workbench-parameters-en.png)

| Category | Method | Input | Quantity |
|---|---|---|---|
| Random search | General random search | Formulas or a UTF-8 CSV with one `formula` column | Maximum attempts per system, including failed attempts |
| Random search | Symmetry site generation | Formula, target space group and formula units | Requested samples per system or task |
| Template substitution | Prototype substitution | Formula and registered prototype database | Maximum candidates retained after filtering |
| Conditional generation | Fixed element set | Elements such as `Li O` in each task, allowing different ratios | Requested samples per task |
| Conditional generation | Property targets · MatterGen | Space group, gap, magnetism, bulk modulus or supported pairs | Requested samples per task |
| Conditional generation | Fixed cell composition | Full cell counts such as `Na4Cl4` for eight atoms | Requested samples per task |
| Conditional generation | Property targets · CrystalFlow | Complete cell counts with pressure, or formation energy | Requested samples per task |
| Unconditional generation | Diffusion sampling | Model profile and task ID. The model determines the elements | Requested samples per task |
| Unconditional generation | Flow sampling | Model profile and task ID. The model determines the elements | Requested samples per task |

Choose a target to filter available profiles. When pasting rows or importing CSV, keep joint targets on the same row. See [generation controls and batch examples](generation-controls.md). Evaluate target properties independently after generation.

Switching methods keeps a temporary copy of each method's parameters and count. General random search, symmetry site generation and prototype substitution share the ordinary formula list. Element sets, complete cells and unconditional inputs remain separate. Task IDs must be unique. **Replay existing candidates** selects fixed-composition inputs from another experiment. Refinement of selected converged results uses frozen inputs and a fixed count.

### Check the scientific parameters

The **Generation parameters** panel uses the same names as the computing tools. Common controls appear first. Expand **More parameters** for the remaining options. The number of columns changes with the available space.

**AIRSS general random search**

- For a batch of compositions, leave `MINSEP` and `VARVOL` on **Auto** to use composition-dependent estimates. Manual overrides apply to the entire batch. Blank fields leave the displayed defaults out of the template.
- Set formula units per cell with `NFORM`, e.g. `1-4`. Choose an operation count with `SYMMOPS` or restrict space groups with `SYMMNO`, e.g. `62,139,221-230`. Switching asks for confirmation. Use `SYSTEM` to constrain the crystal system.
- `MINSEP` accepts positive distances and ranges in Å. Set a default for the other pairs before selecting **Add element pair**. For example, `#MINSEP=1.2-1.5 Na-Cl=2.1-2.6` gives Na–Cl its own range.
- Enter `SLACK` as a percentage. The template stores 25% as `#SLACK=0.25`. Switch on `AUTOSLACK` to set an initial reduction and allow further relaxation of spacing constraints if generation is difficult. Use one directive at a time.
- Higher `PACKING` reduces the estimated initial volume. An explicit `VARVOL` takes precedence. Use `CONS` to limit cell edge ratios, `ACONS` to exclude flat cells and `COMPACT` to reduce the cell. `BREAKAMP` sets the size of random displacements that break symmetry.
- Import a UTF-8 file or edit the **AIRSS structure generation template (.cell)** directly. Simple settings synchronize in both directions. Edit duplicate directives, complex rules and structural blocks in the template. Core inserts the formula for each system. Review displays the first final input. See the [buildcell manual](https://airss-docs.github.io/technical-reference/buildcell-manual/) and [examples](https://airss-docs.github.io/tutorials/examples/).

**Other generators**
- [Symmetry site generation](images/workbench-symmetry-en.png) starts with an example of four formula units in space group 225. For `NaCl`, expect a conventional cell of `Na4Cl4`. The initial volume and separation factors default to 1.1 and 1.0, with up to 10 internal construction attempts per sample. The generator checks compatibility with Wyckoff sites and verifies the initial space group using distance and angle tolerances of 0.01 Å and 5°. Old files that omit formula units still use one.
- **Prototype substitution** ranks prototype formulas before substitution. By default, the oxidation filter is relaxed if no match exists. Turn this off to fail the task on no match. Leave the target group blank to allow all groups. When set, the filter checks unrelaxed structures before truncation and keeps their relative order. Preparation records include exclusion counts and reasons. Strict filtering can leave no candidates.
- **Fixed element set and diffusion sampling** default to one correction per step, position SNR 0.4 and cell SNR 0.2. Set the correction count to zero to disable corrections. Guidance is specific to fixed element sets.
- **Fixed cell composition and flow sampling** default to 100 integration steps. Fixed cell composition enables coordinate annealing with slope 5. Unconditional sampling starts with annealing off and slope 0. Both start with lattice annealing off and an offset of 0 in the interval 0–1. Sampling batch size affects GPU memory and is independent of workflow chunks and relaxation batches.

### Stars, drafts and parameter templates

Select ☆ to pin a field or ★ to move it into **More parameters**. Pins apply only to eligible generation parameters. **Reset layout** only changes field placement. **Reset values** restores editable scientific parameters. Each method's pins live in the client's `settings.json` and apply across experiments, templates and computing environments. Validation reveals invalid fields inside the collapsed panel.

| Action | Effect |
|---|---|
| Templates → Use copy | Load saved inputs, method, registrations, relaxation and resources. Select a destination and recheck the active environment and budget |
| New experiment → Use template | Preview differences for the same method. Apply generation parameters and count while keeping the current systems, task IDs, generator configuration, relaxation and resources |
| Save draft or Configure environment | Save the current form locally. After setup, use Return to draft in Environments and validate again |

For example, applying an NaCl template to KCl keeps the current minimum separation and pair rules if the template's pairs are incompatible. Template formulas, structural blocks and unrecognized directives cannot replace the destination seed. Each template stores only the selected method. Search by method, system or legacy software keyword. A profile-only template with insufficient evidence appears under **Unresolved method**. Older input and parameter drafts open in the same form. Older resource drafts open the **Compute resources** panel.

When leaving a form with unsaved changes, choose **Keep editing** or **Discard changes**. Where drafts are supported, you can also choose **Save draft & leave**. Resume with **Environments → Structure search → Return to draft**.

Missing resources allow editing and saving drafts but block submission. GPU visibility can remain unverified on a login host. Compute-node checks require separate confirmation and allocation.

## Choose Slurm resources

The workbench reads visible partitions, your accounts and node configurations when it connects to a Slurm host. **Reading or refreshing this list does not allocate a node.** The node count describes the partition size. Access, quotas and queues determine whether a request will run.

1. In the SSH wizard or **Environments → Shared settings → Execution and Slurm defaults**, switch between **CPU tasks** and **GPU tasks**. You can save separate partition, account, CPU, memory and time settings for each. Only GPU tasks request GPUs.
2. In **Environments → Structure search → Check by task**, choose the generator, relaxation device and Slurm. CPU work starts with the cluster defaults. MatterGen, CrystalFlow and CUDA relaxation prefer an enabled, dedicated GPU partition. Choose a partition when there is no clear recommendation.
3. Review **New experiment → Compute resources**. The account and GPU lists follow the partition. Ordinary GPU work starts with one GPU of any model. Automatic optimization requires a specific model and one GPU per array element. The total GPU budget is separate. The workbench submits the original scheduler identifiers, even when it capitalizes model names for display.
4. For an optional node check, click **Request and check compute node**. Review the partition, account and GPU request before confirming. It requests one CPU and the selected GPUs for up to a minute, plus queue time. Changing the task or allocation clears the previous result.

**Which values are reused?** Current edits, drafts and copied settings take priority. A new experiment uses the last successful selection for this environment and device on this computer, then saved defaults, then cluster suggestions. Successful node checks and jobs accepted by Slurm update the partition, account, GPU model and count. Cancellation, a failed check and preflight alone leave the last success intact. Save defaults to explicitly change the starting selection.

**Missing choices?** Use **Refresh resources**. Results are cached for five minutes on the current connection. Switching environments or reconnecting triggers a new lookup. If accounts are hidden, leave the account blank for the site default or ask your administrator. **Advanced manual entry** supports custom accounts, multiple partitions and complex GRES. Older agents retain manual entry. Install the matching Linux core separately and reconnect to enable the lists. Only use direct execution on nodes where your site permits computation.

[English mobile example](images/workbench-slurm-mobile-en.png) · [Default settings](images/workbench-slurm-defaults-zh.png) · [Compute node check](images/workbench-slurm-check-zh.png) · [Experiment settings](images/workbench-slurm-experiment-zh.png)

## From an empty host to a sample trial

The screenshots in this section show example paths and model availability. Enter the paths on your computing host and check the detection and preflight results for that environment.

**Already installed?** Open **Environments → Structure search → Overview by category → Structure generators**. Expand the generator and choose **Configure structure generator**. For MatterGen and CrystalFlow, choose the dedicated Python environment and project folder, select **Check installation** and save. TCSP keeps **Check and preview**. A generator may already be installed when the profile is missing.

**Need to install it?** Open **View installation steps** to preselect the generator in the installation assistant. It generates commands for you to run in a terminal. For an existing Core connection and a new MatterGen installation, see the [installation tutorial](generator-installation.md).

On Linux, open **Select or install a local environment**. For SSH, open **Installation assistant** in the connection wizard, even before Core is available. Windows users run the copied Bash commands on the target Linux host. Discovery lists common environment folders without running the interpreters it finds.

1. Select only the features you need. For a small CPU example choose Core and PyXtal. Core defaults to Python 3.12 with venv and pip. MatterGen and CrystalFlow each use a separate uv environment by default. To reuse a venv or Conda environment, select the directory containing `bin/python`.
2. Choose online or offline preparation. Verify the Core and adapter wheels from the maintainer or supply a Core source tree. For offline use, stage a compatible wheelhouse including build dependencies, pinned source checkouts, checksums and weights. The CrystalFlow wheel recipe targets Linux x86_64 with Python 3.11 and CUDA 12.1. Check with the site for patched AIRSSpy commands, relaxation packages, models, Slurm and driver modules. A full clean-machine install remains unverified.
3. Click **Generate step-by-step guide**. Review each command and run it on the target machine. Preserve environments used by active jobs. Verify each success marker in the terminal. Stop on any errors. Click **Return and recheck environment**, choose the Core directory containing `bin/matcsg` and reconnect after upgrading Core.
4. Save each generator environment under a name you recognize. Shared profiles live in `.matcsg/generator_profiles.json` under the computing workspace. TCSP, relaxation models and legacy profiles remain in `.matcsg/resources.json`. Site settings in `agent.json` and existing YAML files remain usable. **Copy an existing configuration** copies its paths for a new name. Select the relaxation checkpoint separately under **Relaxation → Configure relaxation model**.
5. A count of 2/5 means two generators passed at the current check level. Expand entries for files, observed versions and requirements. **Check by task** shows only requirements for your selection. Red items prevent submission. Slurm GPU visibility can remain unverified on a login host.

| Method | Configuration and experiment input | Key settings |
|---|---|---|
| AIRSS | Formulas or a UTF-8 CSV and a default or registered template | [Symmetry, spacing, volume and cell constraints](#check-the-scientific-parameters). Failed attempts count toward the limit |
| PyXtal | Fixed composition such as NaCl | Space group, Hall setting, lattice, sites and minimum distances. `max_count` bounds each construction |
| TCSP | Dataset root with database, templates, embeddings, BERTOS model and vocabulary. Override paths individually if needed | `topn` selects template formulas. Set candidate truncation and metadata retention separately |
| MatterGen | Separate Python 3.10 and project folder. Weights and inventory are detected automatically | Nine checkpoints. Conditioned models support guidance strength. Element ratios may vary |
| CrystalFlow | Separate Python 3.11 and project folder. Weights and inventory are detected automatically | Four checkpoints. CSP preserves cell counts. DNG supports an atom-count prior |
| Relaxation | Configure a trusted checkpoint for the selected backend and choose it in **Relaxation** | Review generation and relaxation devices separately. Workflow chunks, sampling and torch_sim batches have independent controls |

Use unique task IDs and a single generator configuration per experiment. Editing a copy leaves the shared profile intact. **Configure environment** saves the incomplete form. Use **Return to draft** to resume editing. A local draft belongs to one connection and Core directory. Validate again after returning.

| Action | Resource use |
|---|---|
| Recheck | Reads package versions, programs, registrations and paths without inference or scheduling |
| Check software and dependencies | Checks the generator Python environment, connector, inventory, sources and model files without a node request. The connector is the adapter that runs the generator. Checks may read large files |
| Request and check compute node | After confirmation, `srun` requests one CPU and the selected GPUs for up to one minute, plus queue time. It checks GPUs, libraries and file access without loading weights |
| Prepare one-sample trial | Opens a separate experiment with one task and one attempt. Confirm submission to start computation. The original draft remains available |

These controls require the agent features `diagnostics`, `registrations` and `generator_forms`. Older agents retain the original flat checks and **Input source** selector.

### Which path should I enter?

Gray examples starting with **e.g.** are hints. An empty field never submits its example. The form uses actual defaults and paths filled in by the assistant. Each field keeps its explanation as you type. Click a disclosure arrow or use Tab and Enter to open a checklist.

`~/` refers to your home folder on the computing host. Use the actual installation location. For example, if `~/packages/mattergen` contains `mattergen/common/utils/globals.py`, enter only `~/packages/mattergen`. The tree shows files to look for inside that folder. Similarly, leave `config.yaml` and `last.ckpt` off the weights folder path.

**The inventory is normally detected automatically.** For a custom path, enter the full JSON filename under Advanced. If missing, select **Create inventory**, run the generated command on the host and check again.

| What you need | In the installation assistant | When configuring the software |
|---|---|---|
| TCSP dataset | Parent folder `~/packages` | `~/packages/TCSP`, containing both `data` and `BERTOS` |
| Generator project | Enter the project folder for one generator or the source parent for a batch | Project folder such as `~/packages/mattergen` |
| Generator environment | Choose an unused path to create one, or a dedicated existing folder with `bin/python` to reuse one | Enter the environment folder and its `inventory.json` file in separate fields |
| Pretrained models | Defaults to `checkpoints/` or `ckpt-v1.0.0/` inside the project | Automatically detected, including an existing `model/` folder |
| Relaxation model | Place a trusted model in `~/models` in advance | Pick its backend and include the file name, e.g. `~/models/MACE.model` |

**First installation.** Obtain items marked **Prepare in advance** from the maintainer and upload them. The commands make folders marked **Created during setup**. For [offline installation](generator-installation.md), transfer matching Linux and Python wheels including build dependencies, the source checkout with its hidden `.git` folder, and weights and configuration files for the selected models. **Check dependencies and save the inventory** produces `inventory.json` for you.

**TCSP.** Obtain the complete dataset from your site. Leave all five custom paths blank for the standard layout. Override only items stored elsewhere. Examples follow roots starting with ~/. If `vocab.txt` is missing, check `BERTOS/tokenizer/` under the root or select the folder containing the file.

### Share one profile across models

[CrystalFlow on a narrow screen](images/workbench-project-crystalflow-en.png) · [Supplement an installation](images/workbench-project-supplement-en.png)

1. **Check installation.** Review the editable name and the Python environment selected when there is one match. Enter the project folder, e.g. `~/packages/mattergen` or `~/packages/crystalflow`. Save once the basic checks pass and at least one model is ready. A count of `7 / 9` means seven verified models.
2. **Select a research target in New experiment.** Choosing band gap automatically matches `dft_band_gap`. Selecting cell composition and pressure matches `CSP-mp-calypso-60`. **Model profile** shows compatible configurations. [Unconditional diffusion](images/workbench-shared-profiles-en.png) prefers `mattergen_base`. Use **Official model** for `mp_20_base`. When only one model is available it is selected automatically. Preflight rechecks the chosen files, parameters, source and dependencies.
3. **Add models later.** Open the action on a missing model to keep your inputs and select that model. Check again after download. Different models can come from different roots. Each checkpoint must share its model folder with all supporting files. Read-only checks do not download files or allocate nodes.

This form needs `generator_project_discovery`. Older agents keep the model root and inventory fields. Agents without `shared_generator_profiles` keep the per-mode form. Existing profile names remain valid. Reconnect after upgrading.

### First MatterGen installation

Follow the [first installation steps](generator-installation.md#first-installation) in a Linux terminal, then select **Configure with these paths**. For an existing environment, [add missing models](generator-installation.md#add-models) separately.

Select the saved configuration in **Check by task**. Run **Check software and dependencies** and resolve blockers. GPU access still requires a compute-node check. For a trial, choose **Prepare one-sample trial**, then review the device and allocation before deciding whether to submit.

## Prepare Linux for real calculations

The client contains the browser assets. Remote connections use system OpenSSH. Windows users need a Linux computation host. The scientific Python environment, AIRSS, AP, relaxation software, model weights and Slurm belong on Linux. These resources are distributed separately.

In a prepared, version-specific Python 3.12+ environment with the Core dependencies already installed, install the trial wheel and check the tools. Preserve environments used by running and queued jobs.

```bash
python -m pip install --no-index --no-deps ./matcsg-1.0.0-py3-none-any.whl
python -m pip check
matcsg --version
matcsg agent --check
command -v buildcell
ap run search --help
ap run relax --help
```

For a fresh offline environment, first prepare compatible wheels on a connected Linux machine with the same architecture and Python version. Transfer the wheelhouse and your approved scientific resources to the offline host. The commands below cover Core and its base dependencies. Obtain compatible AP, buildcell, Symmetrix, MACE, generator resources and models separately. The project's patched AIRSSpy may differ from upstream packages.

```bash
# Connected host
python -m pip download --only-binary=:all: -d wheelhouse ./matcsg-1.0.0-py3-none-any.whl
# Offline host
python -m venv "$HOME/matcsg-envs/workbench-3"
source "$HOME/matcsg-envs/workbench-3/bin/activate"
python -m pip install --no-index --find-links=wheelhouse 'matcsg==1.0.0'
matcsg agent --check
```

### Register resources on the computing host

Copy [agent.example.json](agent.example.json) to `~/.config/matcsg/agent.json`. Adjust the paths and remove unused registrations. This small example enables direct computation on a personal Linux machine.

```json
{
  "workspace": "~/MATCSGProjects",
  "models": {"MACE": "~/models/mace.model"},
  "supervisor": "auto",
  "slurm_only": false
}
```

- Run `chmod 600 ~/.config/matcsg/agent.json`. Use a private workspace owned by your account and absolute or home-relative paths without symlinks. A host-side `MATCSG_AGENT_CONFIG` may select another trusted configuration.
- On a cluster login host set `slurm_only` to `true`. The automatic supervisor checks user systemd and lingering. The session supervisor starts a detached process. Test a short job across a real logout before relying on it. Use Slurm at sites that terminate processes on logout.
- Register trusted historical roots in `history`. Both control and output directories must be inside allowed roots. Register local reference CIFs under `references`.
- A `formula` profile points to a generator YAML. A `task` profile points to task YAML. Use these for PyXtal, TCSP, CrystalFlow and MatterGen in their supported modes. Choose **Recheck** to launch a fresh agent after editing configuration. SSH may request authentication again. Blueprints and scientific assets remain on the computing host.
- Check the version, tools and available models with `matcsg agent --check`. Check element coverage and run a small example before submitting a large search.

### Optional MatterGen and CrystalFlow integration

AIRSS users can skip this step. Use one dedicated environment per generator. Preserve earlier environments for jobs already submitted. Install the small adapter wheel in each new **generator environment**. Model weights, upstream code, CUDA and the complete scientific dependencies are supplied separately.

```bash
python -m pip install --no-index --no-deps ./matcsg_generators-1.0.0-py3-none-any.whl
python -m pip check
```

For site-managed profiles, set `runtime.python` in the model YAML to that environment's interpreter and `runtime.device` to `cuda`. Check the local model, source tree and dependency inventory. Register a matching task YAML under `profiles` with `kind` set to `task`. Recheck the connection and select the corresponding method and generator configuration in **New experiment**. For Slurm select a site-specific GPU allocation. Verify one generated crystal before requesting relaxation. Preflight checks that the installed external adapter sources match the Core wheel.

### Connect

On **local Linux**, check `command -v matcsg` in the launcher terminal, or set `MATCSG_PROGRAM` to an absolute path before starting the client. Choose **Compute locally**.

For **SSH or Slurm**, choose **Connect to a server** on the welcome screen, or add a connection in **Environments**.

1. **Sign in** with an existing SSH alias, or enter the server address, username and port. An empty port uses the OpenSSH settings, usually port 22. Click **Test connection**. On first contact, copy the complete fingerprint and verify it with your administrator. A changed host key blocks the connection. Enter key passphrases, passwords and verification codes only in the native Windows SSH dialog or the launch terminal.
2. **Choose environment**. Check the hostname and resources of the connected node. Select PATH, `~/.Structure-search` or a discovered virtual environment. Alternatively, specify an existing directory such as `~/miniconda3/envs/matcsg` containing `bin/matcsg`. Use only trusted environments. **Use environment** starts the agent over the same connection and checks the tools, models and workspace. If the list is empty you can still inspect the node. Prepare the Linux core as described above, then scan again. Discovery neither installs software nor runs activation scripts.
3. **Execution**. Slurm is recommended where available and required if the host enforces `slurm_only`. Save separate CPU and GPU defaults. See [Choose Slurm resources](#choose-slurm-resources).

**Windows desktop** connects silently to the last trusted server. A green dot indicates a live connection. Choose **Sign in** when authentication is required. Under **Settings → Remote connections** you can disable startup sign-in and automatic recovery independently.

After a network interruption, the client waits 3, 10 and 30 seconds before successive attempts. Cancel at any time or reconnect manually. Authentication and host identity errors stop retries. Recovery preserves your page and draft and refreshes experiment status. If a submission result is unknown, check the remote experiment list before trying again. The client never automatically repeats a submission or trial.

For the **browser or terminal launcher**, use **Reconnect** on the next launch. The settings icon beside a connection reopens its setup. Literal aliases are read from `~/.ssh/config` or `%USERPROFILE%\.ssh\config`. You can enter other aliases directly. OpenSSH reads your jump-host and identity settings.

Discovery uses a noninteractive Linux shell with `python3` version 3.8 or newer. If only `ssh lab-cluster 'matcsg agent --check'` works, use **Connect to existing agent**. The core itself needs Python 3.12 or newer. Keep standard output free of banners. Configure any required CUDA libraries on the host.

## Read the resource report

For AIRSS with Symmetrix, see [Automatic resource allocation](automatic-computing.md) to set an experiment-wide budget, try one structure per system and interpret the recommendations.

Choose an experiment in **All experiments** and open its resource tab. Select **All systems** or click a system in the table. Hover over a chart to inspect a point. Choose 5 minutes, 30 minutes, 1 hour or the full history. **Pause updates** freezes the display. Sampling continues on the computation host. The logs tab shows the corresponding run messages.

![Simulated per-experiment CPU, memory, GPU and VRAM charts](images/workbench-resources-en.png)

- The **connected node** shows visible CPU, host memory, free disk and visible GPUs. Activity by other users can affect these values. Disk space refers to the home directory during discovery, then to the workspace. Cgroup limits appear separately. A login node with no GPUs can still submit GPU jobs.
- **Compute nodes** in the report show the hardware and limits visible to each worker. Use Slurm allocations for your job's quota. Free node resources can be shared.
- **Experiment usage** includes only verified worker processes and their descendants. CPU usage of 3.2 cores is 80% of a four-core allocation. Summed RSS can count shared pages more than once. Memory peaks use concurrent samples. Short spikes may be missed.
- **GPU usage** shows the busiest verified process's SM utilization. GPU tasks take roughly one driver reading per second within a five-second sample. Averages cover valid readings only. GPU-hours use Slurm allocations and durations. Unallocated, missing and unsupported measurements, including some MIG configurations, appear as `—`.
- **Active time** merges overlapping work across attempts, including resumes. Two systems running together for ten minutes use ten minutes of active time and twenty minutes of summed task time. Queue time merges waits and can overlap other systems' active time. Core-hours use actual CPU seconds divided by 3,600. Slurm accounting can include startup and monitoring overhead. Throughput is attempts per active hour.
- **CPU lower bounds.** A final CPU counter can fall below earlier samples, for example after a timeout. Affected systems and the experiment total show `≥` for observed core-hours and `—` for efficiency. The CSV flags `cpu_incomplete`, reports the lower bound in `cpu_core_hours_lower_bound`, and leaves actual core-hours and efficiency blank. Slurm accounting stays separate.
- **Export report CSV** includes overall and per-system results with their sources once the history has synced. The display uses local time. CSV fields use UTC, seconds, bytes, core-hours and GPU-hours. `simulated=True` marks demo data. `source=ap` indicates older calculation-stage timings. Missing values are empty. If Slurm accounting is still pending for some jobs, the total allocation and efficiency stay blank. Use the refresh button in the resource tab to check again.
- **Offline** views show the last sync time. Surviving jobs keep recording. Reconnect and open the resource tab to catch up. The most recent 30 minutes retain five-second resolution. Earlier measurements are summarized by minute. Earlier runs retain only their recorded data.

## Find an experiment and its files

Select a run in **All experiments → experiment name → Data & files**. The copy buttons give you absolute paths. SSH and Slurm paths belong to the Linux computing host. **Download** saves a copy on your client computer. Demo data has no calculation folder.

1. In **New experiment**, name your experiment. Leave **Save location** blank to use the current workspace, usually `~/MATCSGProjects/`. Enter an existing absolute path, a path starting with `~/`, or a path relative to the workspace. **Browse** lets you select or create a project folder.
2. To use another drive, open **Environments → Shared settings → Storage locations → Add storage location**. Enter an existing directory such as `~/projects` on the computing host. Choose **Check and authorize** and verify the host and path once. Use a directory you own with no write access for other users. Symbolic links are rejected. History roots stay read-only.
3. Choosing `~/projects/Project A` and naming an experiment `Si search` creates a folder like `~/projects/Project A/Si search-a83f2c19/`. Repeated names get different IDs. Review the final path, permissions and free space. Personal quotas can be lower than filesystem free space. Preflight creates no experiment folder. Project folders explicitly created in the browser remain on disk.
4. For Slurm, **Request and check compute node** in **Compute resources** requests a short allocation. The check verifies that the node can read a temporary marker from the login host and has access to the selected directory. The agent removes the marker afterwards. Without this check, only the login host has been verified. Retry later if the cluster is busy.

| What you need | Where to look in **Browse files** |
| --- | --- |
| Configuration, inputs and progress | **Run records** contains `run.json`, `inputs/`, Slurm logs and per-system `worker.log`, `generation.log` and `records/` |
| Initial structures | **Structures → system → generation** contains CELL files. New independent tasks start in `tasks/<task>/<composition>/` |
| Relaxed structures and trajectories | **Structures → system → relax → backend → run ID** contains RES files, `ap.log` and retained trajectories |
| Operation and resource history | **Logs and resources** contains `events.jsonl` and `resources/` |

The read-only browser shows 100 items per page and previews the first 128 KiB of text. Use **3D** for single-structure CELL, RES and CIF files up to 8 MiB and 20,000 atoms. Raw files may include unconverged candidates. Use **Analysis** for verified rankings and batch exports. Browsers with a save picker can stream files larger than 32 MiB to disk. Other browsers may buffer the entire file. If the file changes during transfer, refresh and retry.

After reinstalling or clearing the cache, reconnect and choose **Environments → Shared settings → Restore experiment registrations** to recover workbench experiments, including those on custom storage. Use **Register a run** for read-only imports of command-line runs. Both the run and output directories must be in the default workspace or registered history roots.

Existing experiments keep their paths. Resume retains the original folder. Copying an experiment or loading a template lets you select a fresh destination. Keep both the default workspace's `.matcsg/` index and the experiment folders in place. Retain the newer agent for these directories if rolling back.

## Run and recover an experiment

1. Choose the environment, name the experiment and select direct or Slurm execution under **Compute resources**.
2. **Structure generation**. Choose a method, inputs, quantity and parameters. Paste ordinary formulas or import a UTF-8 CSV with one `formula` column. Use **Check input** to review invalid or duplicate rows. Check the seed and generator configuration.
3. Start with Si, one attempt, one worker and one thread. Use separate lines for `#NFORM=1`, `#SYMMOPS=1`, `#VARVOL=20` and `#MINSEP=1.5`. Try generation alone, then run Symmetrix with a registered model. The first compilation may take time. Force tolerance uses eV/Å and pressure uses GPa. Only torch_sim supports batching. The ASE preset uses CPU. Configure site-specific partition, account, memory, time and GPUs for Slurm. The optional **Request and check compute node** action requests one CPU for up to one minute with your partition, account and selected GPUs. It checks tool and model visibility without loading weights.
4. Click **Check & preview** and review the canonical systems, first generated seed, attempt count, output directory and configuration hash. Preflight creates no run. Choose **Confirm and submit** to run. Resume keeps frozen settings. Copy the experiment to change parameters.

### External pressure and cell relaxation

In **Relaxation**, **entering 0 for Pressure fixes the cell** for Symmetrix and ASE/MACE in the checked upstream and locally patched AIRSSpy 0.1.4 builds. The default `0.001 GPa` (1 MPa) allows atomic positions, cell volume and shape to change. Neither setting gives full cell relaxation at exactly zero external pressure.

Manual and automatic execution use the same pressure setting. Enable **Keep available trajectories** and check the lattice and stress before and after relaxing a strained candidate. A fixed-cell run can also show **Converged**. The torch_sim preset uses separate cell handling.

### After submission

1. Use **All experiments** to inspect per-system progress, stop or resume. DONE is an execution state. CONVERGED is a scientific result. An experiment can finish without any converged structure. Check the scheduler before retrying an unknown job. Existing Slurm retry limits still apply.
2. After a disconnect, reconnect and refresh. If a submission response was lost, use **Restore experiment registrations** to find the run before creating another one. Offline numerical views reflect the last synchronized snapshot. Structure reads, live logs and verified exports need a connection. Reindexing and forgetting affect the local cache only. A damaged cache is quarantined and can be rebuilt.
3. To examine existing data choose **Register a run**. Supply the absolute directory containing `run.json` on the computing host. This read-only view supports schema 3 workflows, schema 4 and 6 task runs and schema 5 automatic searches. Use the existing migration tools on a copy if you only have loose CELL or RES files.

### Review resources before submission

**Compute resources** estimates resource use. The review page shows the checked values and any differences. Validation starts no computation and creates no run directory. Validate again after editing the inputs. Demo uses a simulated node.

- **Tasks and attempts.** Normalizing `Si NaCl Si` gives two systems. With four workers, at most two tasks run at once. Si alone runs one task. Increase attempts in the main form for more searches. Task mode counts distinct IDs. Replay checks the available inputs.
- **Threads and concurrency.** Standard AIRSS uses the larger of the OpenMP and MKL counts. Separate stages use the largest active requirement. Eight tasks at four logical CPUs each need 32 CPUs. With a budget of 16, reduce concurrency to four. Direct execution also respects CPU affinity and known cgroup limits. Set one worker for direct CUDA generation or relaxation.
- **Recommendations.** For direct execution, set an optional CPU limit for this run. Recommendations start with one worker without a limit. Review changes before choosing **Apply recommendations**. **Single trial** changes attempts to one per system. Choose **Restore settings** to undo the suggestions. Templates exclude display units and the personal limit. With older agents lacking `cpu_budget`, only the workbench checks this limit.
- **Chunks and time limits.** With 10 attempts per call and 600 seconds per candidate, standard AIRSS allows up to 6,000 seconds per full call and 1,800 seconds for three remaining attempts. Larger chunks can reduce launches and make progress updates and recovery coarser. A generator can set its own preparation timeout with `runtime.timeout`. Limits are submitted in seconds. Leave the cumulative limit blank to omit it. Resumed tasks retain previous active time. Slurm job limits still apply.
- **Slurm.** A blank CPU request uses the thread budget per array task. Four systems with two workers, four CPUs per task and `gpu:1` request up to eight CPUs and two GPUs at once. Array batches, queues and quotas affect actual allocation. Neither login-node readings nor the one-CPU probe limit the job.
- **After the run.** Compare concurrency and per-task requests with allocated core-hours and GPU-hours, actual CPU core-hours and sampled GPU utilization in Resource monitor and CSV. Budget columns repeat the experiment settings on each row. Do not sum them. Missing budgets and measurements remain blank. Compare queue time, active time, throughput and converged counts using the same systems, model and attempt limit.

### Symmetrix and CUDA

Check the compute node before using GPUs. If `libcudart.so` is unavailable, load a CUDA toolkit compatible with the Symmetrix backend and driver in the environment that starts the Agent. Reconnect and check again. Avoid creating links to other runtime versions. The check only tests this library name. Run a single real relaxation before scaling up. CPU execution does not need this library.

## Analyze and export

Rankings use verified converged candidates within each experiment, task and actual composition. Top N defaults to 10. ΔH is relative to the group minimum in meV/atom and includes the upper boundary. A warning identifies short or partial results. Choose **Compare** under **All experiments** to see each composition, model hash, pressure, convergence and minimum independently for each run. Check calculation conditions before interpreting differences.

AIRSS search relaxes one candidate at a time. For batched torch_sim relaxation, generate candidates first, then replay them in a new experiment. Set both **Attempts per chunk** and **Relaxation batch size** to the desired batch size. Test one candidate first. Some AP builds omit the final convergence flag from the RES. If the ranking is empty, choose **Inspect failed candidates and reasons**. A missing flag makes the record INVALID. Replay in a new run using an AP build that writes `REM ML Relax converged True` or `False`. Keep the original files intact.

The viewer uses lattice rows in Å and fractional positions. Repetition is visual only. Use **Trajectory** for saved frames. Click a chart point or move the slider to inspect up to 5,000 frames starting at zero. Volume is in Å³, stored potential energy in eV/atom and maximum atomic force in eV/Å. The energy curve does not replace the enthalpy ranking. Match up to 50 converged candidates from one group against a registered CIF or group similar structures without changing rankings. **Relax selection** freezes up to 1,000 selected converged structures in a new CELL library with provenance. Review the model, pressure and settings before starting a new run. Original results remain intact.

Choose a selection or per-group low-enthalpy results for ZIP export. Each archive contains a CSV and provenance. CELL is the initial input, RES is the available result and CIF uses the relaxed structure when available. Unavailable formats are omitted. Selection is frozen before file verification. New commits are available in a subsequent export. Verification failures abort the download.

### Compare server folders and ZIP layouts

MATCSG 1.0.0 reads Slurm resources, provides extended AIRSS controls and retains composition folders, replaying a selection and permanent deletion. The agent advertises each feature when it connects. Preflight and submission bind the layout to `runs/<experiment-id>/run.json`. Resume reads the original manifest. Existing data stays in place without rewriting or recomputing results.

| Input and schema | Under `outputs/<experiment-id>/` on the host | Example grouped ZIP entry |
|---|---|---|
| Ordinary formula 3 or automatic search 5 | `NaCl/generation/` | `structures/NaCl/000001.cell` |
| Older independent task 4 | `tasks/Fe-O/generation/` | `structures/Fe-O/Fe2O3/000002.cell` |
| New element set 6 | `tasks/Fe-O/Fe2O3/generation/` | `structures/Fe-O/Fe2O3/000002.cell` |
| New fixed cell 6 | `tasks/fixed-1/NaCl/generation/` | `structures/fixed-1/NaCl/000001.cell` |
| New unconditional generation 6 | `tasks/task-1/Si/generation/` | `structures/task-1/Si/000003.cell` |

Next to `generation/`, the `relax/<backend>/<run-id>/` directory contains relaxed structures, retained trajectories and a `fail/` subdirectory. Schema 6 keeps task-wide logs, summaries and `packed.res` under `tasks/<task>/relax/<backend>/<run-id>/`. Parseable failed structures stay with their composition. Unreadable files go under `unclassified/`. An attempt with no structure file records only its failure. The CLI defaults remain unchanged.

**Export results** defaults to **Group by task and composition**. Choose **Flat directory** for the previous paths, such as `structures/000002.res`. The CELL, RES and CIF for one candidate share a six-digit number. Append the file extension to `file_stem` from `candidates.csv`. Inspect `provenance.json` for the source and layout. Demo exports contain a labelled CSV and provenance only.

## Logs, upgrades and rollback

In each new experiment folder on Linux, `runs/` holds control records, `outputs/` holds scientific results and `.matcsg/` holds registrations and operation logs. The browser downloads exports. **Calculation logs** reads the most recent 64 KiB per source, then appends new bytes. Filter operation events by UTC date and level, or search raw logs by text. Inspect raw logs for sensitive text before sharing them. **Settings** previews a diagnostic report filtered by experiment, severity and date. Client diagnostics rotate at approximately 10 MB and expire after 30 days.

User data lives in `$XDG_DATA_HOME/matcsg` or `~/.local/share/matcsg` on Linux, and `%LOCALAPPDATA%\MATCSG` on Windows. Exit the client and back up this folder before upgrading. Extract the new client separately. Keep the old client, verify restored templates and run a small case. Install the new Core in its own environment and keep old environments until previous jobs finish. To roll back, stop the new client, restore the backup, launch the previous client and choose a compatible Core. If the protocol differs, use offline cached results until versions match. Preserve the original scientific directories.

<a id="migration"></a>

## Migrating from CryoXplorer

Install matching client, core and adapter releases in separate environments. Use `matcsg run`, `matcsg status` and the other `matcsg` subcommands. Python modules are now `matcsg` and `matcsg_client`. Environment variables use the `MATCSG_` prefix. Keep the old checkout, commands and imports in their original environment until queued and running jobs finish.

Close both clients and back up the old data folder. With the standalone client installed, preview the Linux migration before applying it.

```bash
old="${XDG_DATA_HOME:-$HOME/.local/share}/cryoxplorer"
matcsg-client --migrate-from "$old"
matcsg-client --migrate-from "$old" --apply
```

For the Windows desktop package, run PowerShell from the extracted directory.

```powershell
$old = Join-Path $env:LOCALAPPDATA CryoXplorer
& .\_runtime\python.exe -B -m matcsg_client.launcher --migrate-from $old
& .\_runtime\python.exe -B -m matcsg_client.launcher --migrate-from $old --apply
```

Only validated preferences, templates, SSH hosts and scheduling defaults are copied. Select and verify the computing environment again. Migration opens no connection and omits credentials, session state, executable directories, experiment caches, drafts and trash. Conflicting files, links and unsafe permissions stop the import. Use `--data-dir` to select a separate fresh destination. Original files stay intact.

The Linux agent reads `~/.config/matcsg/agent.json` by default. Add trusted parents of the old run and output directories to `history` in the new configuration. Verify with `matcsg agent --check`, then use the workbench history import to select the directory containing `run.json`. Historical experiments allow viewing and export only. Resume them in the original environment or create a new MATCSG experiment in a fresh directory.
