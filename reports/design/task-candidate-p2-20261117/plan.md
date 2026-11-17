# P2 implementation boundary

1. Keep schema-3 formula runs unchanged on disk; add schema-4 `generation-tasks` manifests with a `tasks`
   mapping. Independent `task_id` is the execution/lock key, never a composition placeholder.
2. Add `run --task-config FILE`: versioned YAML with one generator/resource configuration and a list of
   independent task conditions. Modes are declared by the existing registry descriptor; Adapters normalize
   conditions and validate actual candidates. AIRSS/TCSP remain formula-only. No second registry.
3. Reuse prepare_run publication, the existing loop, AP, frozen preparation and Records transactions.
   Add small task lookup helpers rather than duplicate the loop. Control stays RUN/TASK_ID; public outputs
   are OUTPUT/tasks/TASK_ID/{generation,relax/BACKEND/RUN_ID}. Schema-3 paths stay OUTPUT/FORMULA.
4. Add shared CELL inspection: actual composition, counts, finite 3D lattice/coordinates/PBC. Validate both
   generate and relax inputs, fixed reduced composition and Adapter conditions. Keep invalid candidates as
   INVALID records with reasons; do not feed them to AP. Candidate identity is filename plus task identity,
   independently of composition. No geometric deduplication.
5. Extend the existing terminal transaction for schema-4 identity/composition and validate frozen input versus
   endpoint composition. Keep intent, locks, artifact hashes and terminal-JSON-last; do not migrate records.
6. Use task identity in local/Slurm/status/progress without changing cancellation deadlines or CPU scheduling.
   Match only applicable composition references; preserve no_reference/unknown. Rank only within one reduced
   composition, requiring an explicit filter for multi-composition selection. No cross-composition stability claims.
7. Test with a test-only mixed-composition Adapter and real temporary preparation subprocesses plus fake AP:
   modes, malformed inputs, partial invalid pools, identity, resource changes, cancellation/recovery, intent faults,
   ranking/matching and old formula compatibility. Then run the P0/P1 complete suite.

Intentional old-contract correction: generate-only ingestion now rejects malformed/wrong-composition CELLs,
matching the basic validation applied before relaxation. Existing valid task records and saved schema stay intact.

Expected code: new tasks.py / candidate validation, small registry additions, preparation/frozen identity,
workflow preparation and ingestion, records schema/path validation, worker/executor/status lookup, CLI entry,
evaluation extensions; tests and relevant docs. Science algorithms, optimizer/model parameters and scheduler
resource semantics are out of scope. Stage-specific tests must pass before proceeding.
