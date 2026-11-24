# Generator runtime and optional Python isolation

MatterGen and CrystalFlow require an independent `runtime.python` and use the existing external bridge after native
GPU verification. There is no new process manager: AP supervision, Core finalization, freezing and Records remain
the same. See [model setup](../../docs/usage.md#external-model-generators) for source, local model and environment inventory fields.

No new settings are required for existing AIRSS/TCSP commands. Generation defaults to Core's Python and CPU;
its default thread counts retain the existing CLI OMP/MKL values. Relaxation keeps its own backend/device.
No framework, environment installer, model download or additional dependency is introduced.

## One optional configuration block

Add `runtime` to the existing **Generator resource YAML** selected with `--generator-config`, or referenced by
`generator_config` in a task YAML. It is separate from algorithm `generator_options` such as TCSP `topn`.
For example, after replacing the resource path with your own existing TCSP resources:

```yaml
resource_root: /path/to/local/tcsp-resources
runtime:
  omp_threads: 2
  mkl_threads: 1
  device: cpu
  timeout: 600
  env:
    TOKENIZERS_PARALLELISM: "false"
```

| Optional key | Meaning / default |
| --- | --- |
| omp_threads | Positive generation OpenMP thread count; default saved relaxation/CLI OMP setting. |
| mkl_threads | Positive generation MKL thread count; default saved relaxation/CLI MKL setting. |
| device | cpu (default) or cuda; must be declared supported by the Generator. |
| cuda_visible_devices | Optional single GPU index or full UUID; requires cuda and must stay inside inherited visibility. |
| env | String environment overrides; managed thread/device/Python variables are rejected. |
| python | Executable interpreter path, relative to this YAML or absolute; omitted means Core Python. |
| timeout | Positive seconds for one generation sampling invocation, including startup and resource checks. |

**AIRSS/TCSP generation currently declares CPU support only.** A cuda request is rejected, rather than pretending
that GPU visibility moves their current CPU algorithms to GPU. Future Adapters must declare and honor device support.
`CRYOX_GENERATOR_DEVICE` communicates the selected device to the Generator; it does not move model tensors itself.

AIRSS build-only may use generation runtime settings. AIRSS combined seed/search with relaxation remains one
AP invocation using the original relaxation resources; nonempty separate runtime overrides are rejected for that
combined path. Candidate replay does not execute a Generator. Default commands keep their current behavior.

Without timeout, the existing candidate_timeout budget applies (times the AIRSS batch size, or once for finite
preparation). An external Generator's Core validation subprocess uses the existing candidate_timeout separately.
The run's total max_running_time still limits preparation/validation and later relaxation. Termination grace and
result validation can add cleanup time; timeout is not a promise of instantaneous process disappearance.

## CPU / GPU allocation

Local CPU tasks keep the existing logical CPU slot allocator, sized for the maximum generation/relaxation thread
budget because the stages run sequentially. A declared GPU in either stage requires workers=1 locally. The existing
GPU path retains its affinity behavior; thread limits and available logical CPU capacity are checked, without a
physical-core or GPU-exclusive lease guarantee.

Slurm retains one array job per task and the existing submit/status/retry/lock handling. cpus-per-task must satisfy
the larger stage budget. Either stage using CUDA requires positive GPU gres, e.g. `--gres gpu:1`. Sequential stages
can reuse the allocated GPU; CryoXplorer does not split jobs, reallocate GPUs or coordinate separate runs.

GPU inventory/visibility is checked on execution using nvidia-smi, not on a CPU-only submission node. An explicit
visible device cannot expand an inherited CUDA_VISIBLE_DEVICES allocation. This verifies visibility only, not model
CUDA compatibility, driver performance or exclusive ownership. MIG and multi-device generation selection are not
part of this minimal interface. CUDA validation in this release was tested using fake inventory, not real GPU models.

Generation receives its own thread/device environment and does not inherit Symmetrix runtime selection/cache flags.
Core validation uses CPU. Relaxation then constructs its own original backend environment. Slurm array job IDs keep
the existing normalization. Arbitrary environment variables cannot override the dedicated resource controls.

## Optional external interpreter

Only finite-candidate Generators declaring an external Adapter can opt in. AIRSS and TCSP keep their current
registered same-environment paths; setting python does not magically make an undeclared external backend available.
A future compatible Generator's resource YAML may add:

```yaml
runtime:
  python: /path/to/existing/environment/bin/python
  device: cpu
```

The interpreter must already exist and be executable. Preflight actually runs it in isolated mode, verifies Python
>=3.10, and freezes its executable/prefix/version plus binary and bridge hashes. Venv symlinks are preserved so
bin/python is not accidentally resolved into a different base environment. The actual external run must report the
same interpreter identity. Resume rejects a changed interpreter or bridge.

The target environment **does not need CryoXplorer installed**. It needs the selected external Adapter module and
its own algorithm dependencies. The standalone bridge uses only Python's standard library. Core passes version-1
JSON and CELL files, not pickled Workflow/Structure objects. PYTHONPATH/PYTHONHOME and inherited environment-prefix
markers are removed; `-I` prevents accidental Core imports. The selected interpreter's binary directory is prepended
to PATH for its own subprocesses. Nothing is installed, activated, downloaded or removed automatically.

Dependencies and external Adapter code are not completely locked by binary/prefix fingerprints: include important
model/template/Adapter files in the existing resource declarations. P3 is not a full environment reproduction tool.
The interpreter and bridge must remain available/unchanged for resume, just as declared scientific assets must.

## Shared execution and failure handling

```text
Default:  existing AP supervisor -> Core generation.worker -> prepared.json
External: existing AP supervisor -> external Python / standalone bridge -> temporary bridge-result.json
                                   -> supervised Core generation.worker --external-result -> prepared.json
Both:     existing frozen promotion -> same batches -> optional AP Relax -> same Records transaction
```

The extra Core subprocess is necessary: structure parsing and hash validation must remain bounded and cancellable
without installing Core inside the external environment. It reuses the existing preparation worker/finalizer.
bridge-request.json/result.json are temporary versioned IPC, not checkpoints or a second state store.
Only prepared.json with its existing hash and atomic promotion authorizes candidate freezing.

Startup errors, missing dependencies, abnormal exits and generation timeout are logged in generation.log; no fake
candidate is committed for preparation failure. Missing dependencies retain environment_error classification.
Complete frozen candidates are validated and reused; incomplete sampling or incomplete Core validation may restart
preparation. No internal diffusion-step checkpointing is promised.

The original outer first-cancellation deadline is **15 seconds**. AP retains its inner five-second TERM grace.
For external generation on Linux, the same supervisor temporarily adopts orphan descendants, cleans only its owned
process group and reaps them. Post-KILL reaping is bounded by one additional second; failure is reported, not called
success. Normal leader exit is also checked for surviving descendants. Adapters must keep managed children in the
same process group; detached daemons are outside this contract. Use the existing independent workers, not concurrent
AP supervisors from multiple threads in one Python process.

Records schema 3/4, publication intents, terminal JSON, candidate naming and scientific optimizer parameters stay
unchanged. Runtime is frozen inside the existing Generator config; older saved configs lacking runtime use defaults.

## Minimal P4 Adapter requirements

Extend the existing registry, without changing Workflow or executors:

```python
GeneratorSpec(
    "candidates", "cryoxplorer.generation.my_sampler",
    modes=("unconditional",),  # only modes actually implemented
    external_adapter="my_sampler_runtime",
    devices=("cpu", "cuda"),  # only devices actually implemented
)
```

The Core frontend implements lightweight configuration/resource/condition/candidate checks. The external module
implements the existing `prepare(formula, template, workdir, config, num_structures=None)` or
`prepare_task(request, template, workdir, config, num_structures=None)` and returns kind=candidates, ordered CELL
Paths and optional generated_count/candidate_errors/resource hashes. All files belong under workdir/candidates;
required resources must be declared. Runtime settings are removed from algorithm config and conveyed as environment.
Core independently validates actual structure/composition and writes the existing prepared checkpoint.

Model weights, scientific properties and model/GPU compatibility still require separate integration validation.
See the [P3 report](../design/generator-runtime-p3-20261117/report.md) for actual test results, research choices,
complexity audit and per-file code additions/deletions.
