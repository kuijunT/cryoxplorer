# 01 · Prepare the inputs

[中文](README.zh-CN.md) · [Tutorial](../../docs/README.md) · [02](../02-generate/README.md) · [03](../03-relax/README.md) · [04](../04-analyze/README.md)

From the checkout root in Bash, activate your Core environment. Run this block once and keep the same shell for the next lessons. A second copy starts an independent exercise. For durable results, use a fresh directory on persistent storage instead of temporary storage.

```bash
export EX="$PWD/examples"
export WORK=$(mktemp -d "${TMPDIR:-/tmp}/matcsg-lesson.XXXXXXXX")
cp -R "$EX/01-prepare-inputs" "$WORK/inputs"
echo "$WORK"
```

**Choose the smallest useful input**

| Generator | Supplied input | Prepare locally |
|---|---|---|
| AIRSS | `si.cell`, `formulas.csv` (Si, C) | Compatible `ap` and `buildcell` on PATH |
| TCSP | `tcsp.yaml` | TCSP extra, database, CIF library, embeddings, BERTOS model and tokenizer |
| PyXtal | [NaCl configuration](../generators/pyxtal.yaml) | Core with the PyXtal extra |
| MatterGen | `mg-{base,chemical}*.yaml` | Independent Python, source, model for the selected mode, environment inventory, allocated GPU |
| CrystalFlow | `cf-{csp,dng}*.yaml` | Independent Python, source, matching checkpoint/config/scalers, inventory, allocated GPU |

For TCSP, edit `resource_root` in your copy of `tcsp.yaml`. For a GPU example, edit the four paths in its model YAML in `$WORK/inputs`: `source_root`, `model_dir`, `environment_file`, and `runtime.python`. Keep the corresponding `*-task.yaml` beside it. Relative model paths resolve beside the model YAML; the task resolves `generator_config` beside the task YAML. Supply real paths directly in YAML. [Environment setup](../../docs/installation.md).

The sample paths follow the installation assistant defaults. The [shared workbench profile](../../docs/workbench.md#share-one-profile-across-models) uses the parent folder, for example `~/packages/mattergen/model`. The command line uses a specific model directory, such as `~/packages/mattergen/model/chemical_system`. Check the actual location on your computing host.

For evaluation, `references.csv` resolves `NaCl.cif` beside the CSV. This teaching reference was constructed from two interpenetrating fcc sublattices in an ideal cubic rocksalt cell with chosen edge 5.64 Å and eight explicit sites. For scientific use, substitute a traceable measured or calculated reference.
