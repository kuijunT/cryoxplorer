# MATCSG design and interfaces

In MATCSG 1.0.0, the browser and desktop window use the same local API v1.
`matcsg-client` connects to `matcsg agent` over a local pipe or SSH using protocol 1.
The agent and the Linux CLI share the workflow planner. Workbench preflight and automatic
CLI previews return a plan. A manual `matcsg run --dry-run` also creates a run that can be resumed.

Check the [CLI parameter reference](../cli-parameters.md#workbench) for differences between
fresh form values and CLI defaults. The [task contract](task-contract.md) defines how a run
records a task ID, requested conditions and the actual composition of each candidate.

- [Data layer design](datasets-architecture-design.md)
- [Generator adapters](generator-contract.md), [tasks and candidates](task-contract.md) and [runtime isolation](generator-runtime.md)
- [Resource selection proposal](workbench-resource-configuration.zh-CN.md) covers the original preview and concurrency requirements. [Automatic computation design](compute-performance-optimization.zh-CN.md) covers calibration and performance criteria.
- For current behavior, see [resource review](../workbench.md#review-resources-before-submission) and [automatic allocation](../automatic-computing.md).
- [Model environments](../maintenance/model-environments.md) and [TCSP reference candidates](../../tests/fixtures/tcsp/README.md)

Dated design notes describe the project at that time. Check the [current guides](../README.md)
for supported options. Paths under `reports/` refer to local research records.
