# Set up MatterGen or CrystalFlow

[简体中文](generator-installation.zh-CN.md) · [Workbench guide](workbench.md)

Install the workbench, Linux core and adapters from the same release. Existing model weights can stay in place.

**Which directory do I enter?** For a MatterGen band gap experiment, select the separate Python environment directory and project directory `~/packages/mattergen` in the workbench. Check that discovery reports `dft_band_gap` as available. For the [CLI example](generation-controls.md), set the interpreter `runtime.python` (including `bin/python`), source folder `source_root`, inventory file `environment_file` and specific `model_dir` such as `~/packages/mattergen/checkpoints/dft_band_gap` in the model YAML.

Connect to the host where you will run experiments. Under **Environments → Structure search**, open the generator in the overview.

| What you have | Where to start |
|---|---|
| A working profile | Select your research target and **Model profile** in a new experiment |
| Installed software and weights | Choose **Configure structure generator** and [enter two folders](#enter-two-folders) |
| An installation with missing weights | [Add models](#add-models) from a missing item or the installation assistant |
| A new host | Open the installation assistant and follow [First installation](#first-installation) |

## Enter two folders

`~/` means your home folder on the computing host. Use the actual locations on that host. Gray example text shows how far down the folder tree to go.

| Field | MatterGen example | CrystalFlow example | How to check |
|---|---|---|---|
| Python environment | `~/matcsg-envs/mattergen` | `~/matcsg-envs/crystalflow` | The folder contains `bin/python`. Leave that suffix out of the field |
| Project folder | `~/packages/mattergen` | `~/packages/crystalflow` | The folder contains a hidden `.git` and either `mattergen/` or `diffcsp/` |

1. Keep the suggested profile name or give it a memorable new name. Check the automatically selected environment. If several match, choose the dedicated one containing this generator.
2. Enter the project folder and select **Check installation**. The first pass can take time to verify large files. It does not download anything, load models or request a compute node.
3. Check the Python environment, project source, generator connector and environment inventory. Once all four checks pass and at least one model is ready, select **Save configuration**. For example, `7 / 9` means you can use seven models. Reuse an identical profile if the workbench finds one.
4. Choose a research target in a new experiment. An element set selects `chemical_system`. Unconditional diffusion prefers `mattergen_base` and also offers `mp_20_base`. Preflight verifies the selected files again.

[See a CrystalFlow check on a narrow screen](images/workbench-project-crystalflow-en.png) · [See a partially installed MatterGen project in Chinese](images/workbench-project-partial-zh.png)

### When to open Advanced settings

Expand **Advanced settings** to inspect the chosen folder for each model. Workbench looks in your override, saved locations, the official project folder and the older `model/` folder, in that order. It uses the first complete, verified folder for each model. Different models can live in different locations. Each checkpoint must stay with its own supporting files. Discovery leaves files in place.

- **Model root** takes the parent of individual model folders, such as `~/packages/mattergen/checkpoints`. Existing `model/` folders usually require no override.
- **Environment inventory** takes a full JSON filename. An explicit path takes priority. Otherwise the workbench looks for a valid inventory saved for this generator and environment, then `inventory.json` in that environment. Existing inventories can have other names.
- **Restore automatic detection** clears both overrides on this form and runs the checks again. Saved profiles and files stay intact.

## First installation

Extract the Windows client and open `Linux-Core`. Upload `matcsg_generators-1.0.0-py3-none-any.whl` and `SHA256SUMS` to `~/matcsg` on the server. If you still need the main environment, see [Prepare Linux for real calculations](workbench.md#prepare-linux-for-real-calculations). Leave environments used by running jobs alone.

1. Open Bash on a Linux machine where you may install software. For a remote host, open PowerShell and enter `ssh user@host` with the login and host supplied by your site. Run the remaining steps on the Linux host.
2. In the installation assistant, start a fresh installation. Check the project path, dedicated Python environment and connector package. Choose a path that does not exist for a new environment. Reusing an environment installs dependencies in it. Choose an idle, dedicated one.
3. Choose models and a download method. Select **Generate step-by-step guide**. The first command lists tools and package hashes. Compare the hash with the matching line of a trusted `SHA256SUMS`.
4. Copy each step into the terminal, paste the entire block and press Enter. Check for the matching `[OK]` and step number before confirming in the assistant. If missing, fix the issue and repeat the step. The assistant only prepares commands.

| Stage | Expected result | If the step fails |
|---|---|---|
| Get the project | Git revision matches the supported commit | Ordinary source ZIPs lack `.git`. Use the generated clone command in a fresh location |
| Create an environment | New environments show Python 3.10 for MatterGen or 3.11 for CrystalFlow | Check the purpose of an existing folder before reusing it |
| Install software and dependencies | Every dependency step shows its completion marker | Check network access or offline packages. Include the dedicated CrystalFlow dependency step |
| Install the connector | The environment can find the generator connector | Verify the version and look for `generators` in the uploaded filename |
| Obtain or verify models | Verified models are skipped | Check the source below. Keep damaged files and use an empty destination for replacements |
| Create the inventory | Dependency checks pass and `inventory.json` appears in the environment | An existing file is preserved. Check if you can select it under Advanced |
| Return to configuration | Choose **Configure with these paths** to review checks and model counts | Resolve each issue, then save. Submitting a trial is a separate confirmation |

**Offline installation.** Transfer the pinned checkout with its hidden `.git` folder. Ask the site maintainer for Python, all build and runtime wheels for the target Linux, Python and CUDA versions, and checksums. Select **Offline** and enter the uploaded wheel folder. For MatterGen, stage complete files for the selected models. For CrystalFlow, place the official `ckpt-v1.0.0.zip` in the project folder or extract it first. Verification-only commands inspect extracted files.

## Add models

1. Use the action next to a missing model to keep the current form and preselect that model. Alternatively, [open the assistant for existing models](images/workbench-project-supplement-en.png), enter the project path and choose **Check installed models**.
2. Choose all or select models. To inspect files without changes, choose **Verify existing files only**. Open the official resources in a browser or copy links to a machine with internet access.
3. Run the generated steps in Bash. This workflow leaves the Python environment and generator installation alone. Return to configuration and check again, or rescan the saved profile.

| Project | Download and verify |
|---|---|
| [MatterGen source](https://github.com/microsoft/mattergen) | [Official instructions](https://github.com/microsoft/mattergen#get-started-with-a-pre-trained-model) and [Hugging Face checkpoints](https://huggingface.co/microsoft/mattergen/tree/main/checkpoints). All nine models need about 4.3 GiB. A clone may contain only Git LFS pointers. Prefer Git LFS or choose direct official files. Each model needs its own `config.yaml` and complete `checkpoints/last.ckpt` |
| [CrystalFlow source](https://github.com/ixsluo/CrystalFlow) | The [release page](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1) provides a separate [four-model ZIP](https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip). Commands verify the full archive before extracting missing files. Each model needs one `.ckpt` plus `hparams.yaml`, `lattice_scaler.pt`, `prop_scalers.pt` and `prop_scaler.pt` |

Use the first line of each example as the project folder. The other lines are for checking its contents.

```text
~/packages/mattergen/
├── mattergen/common/utils/globals.py
└── checkpoints/
    ├── mattergen_base/
    └── chemical_system/
        ├── config.yaml
        └── checkpoints/last.ckpt

~/packages/crystalflow/
├── diffcsp/
└── ckpt-v1.0.0/
    ├── CSP-mp-20/
    ├── DNG-mp-20/
    ├── CSP-mp-calypso-60/
    └── DNG-mp-20-Ef/
```

## Troubleshooting

| Message | What to do |
|---|---|
| Git LFS pointer | Use the missing weight action. If LFS cannot connect, choose direct official files and regenerate commands |
| Missing supporting file | Open **Required files** and check the filename in the same model folder |
| Checksum mismatch or multiple checkpoints | Preserve the originals. Obtain the complete model in an empty folder and select the new root under Advanced |
| Unsupported source revision | Select **Supported version** and clone the [pinned MatterGen](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16) or [pinned CrystalFlow](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc) into a new location |
| Missing connector | Run the connector step for that dedicated environment and check again |
| Missing inventory | Select **Create inventory**. Run the command and check for `inventory.json`. If an incorrect override remains, select the generated file or restore automatic detection |
| Four paths still required | An older Core can still use the original form. Connect to the updated Core and refresh to enable project discovery |

Successful discovery verifies your files. **Check software and dependencies** goes further in the trusted environment. **Request and check compute node** requests resources separately. **Prepare one-sample trial** opens a draft and runs only after submission.
