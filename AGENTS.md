# Repository instructions

## Scope and completion

- Keep project changes inside `/home/taokuijun/airss-benchmark/` unless the user explicitly names another target.
- Preserve unrelated work in the existing worktree.
- For an implementation request, continue through the requested change, affected validation, and required documentation
  updates before handing off.
- Ask only when a missing choice would materially change the result or an irreversible action needs authorization.

## Code style

- Follow the surrounding style and keep lines within 120 characters where practical.
- Keep short calls and collections on one line when readable; avoid unnecessary wrapping.
- Prefer direct code over extra abstractions. Small, cohesive functions do not need splitting.
- Do not reformat unrelated code.

## Project documentation

Read and update only the documentation relevant to the task:

- `docs/architecture-evolution.md` for architecture, module boundaries, data flow, workflow, and major design decisions.
- `docs/troubleshooting-fixes.md` for reproducible runtime, configuration, or environment problems. Record the symptom,
  evidence, root cause, fix, verification, and remaining risk.
- `docs/module-change-history.md` for API, schema, CLI, default behavior, output format, or module responsibility
  changes.
  Record the date or task ID, affected files, change summary, and compatibility impact.

Do not document formatting-only edits, comments, or temporary debugging. Keep durable records concise.

## Verification

- Run the smallest meaningful checks for the affected behavior.
- Local unit tests use disposable fixtures and have no production access. Run affected tests, fix failures caused by the
  requested change, and rerun them without asking for approval at each step.
- Broaden testing only when failures, cross-module impact, or unresolved uncertainty justify it.
- Report changed files, validation performed, documentation updates, and any remaining risk.
