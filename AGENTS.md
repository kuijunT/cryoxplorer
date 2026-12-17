## Code Quality and Review

Verify the requested behavior and check affected callers and backends for regressions.
For implementation tasks, fix failures introduced by your changes and rerun affected checks.
If a check is blocked, continue with independent checks and report what remains unverified.

### Project environment

Activate the project environment in each fresh shell before running Python, CryoXplorer, tests, or review tools.

```bash
source /home/taokuijun/.Structure-search/bin/activate
```

Run those commands in the same shell. If activation fails, do not fall back to another environment.
Use the existing configuration and prefer declared versions. Follow the approval process in
**Open-Source Reuse and Dependency Management** before installing tools or changing their configuration.

### Validation by impact

Combine applicable rows. Start with affected files and interfaces. Expand scope for failures or unresolved risks.
Use installed, configured tools and report any required tool that is missing or unconfigured.

| Change or request | Checks |
| --- | --- |
| Any Python change | `ruff check`, `ruff format --check`, and focused `pytest` unit tests. |
| Module-level change | Pyright where applicable. |
| Security-sensitive Python code | Bandit. |
| Shared module, public API, workflow, or multiple backends | Integration or regression tests covering affected paths. |
| Core workflow or architecture | Applicable static checks including SonarQube, integration tests, and cross-backend regression tests. |
| Dependency declaration or lockfile | `pip-audit` and relevant installation and import tests. |
| Explicit security or comprehensive review | All applicable configured quality and security checks. |

Add or update tests for features, bug fixes, and behavior changes. When practical, confirm a regression test fails
on the original code and passes after the fix. Use `pytest-cov` for coverage and `mutmut` only when evaluating
test effectiveness.

Also run `pip-audit` when explicitly requested. Review new dependencies for maintenance, known vulnerabilities,
compatibility, and overhead. Do not upgrade or replace dependencies to fix unrelated warnings.

### Review and reporting

- Inspect the full staged and unstaged diffs and any new files created for the task. Preserve unrelated user edits
  and formatting.
- Trace shared interfaces through every affected path and backend. Check assumptions, edge cases, API compatibility,
  side effects, and test gaps. Where relevant, check paths, file handling, data integrity, cleanup, and error handling.
- Explain what changed, why, and its impact. List reviewed files and interfaces, actual commands, test counts by
  outcome, and coverage if measured. Distinguish passed, failed, skipped, and unavailable checks. Explain omissions.
- Report static analysis and review findings by severity, including existing failures and unresolved risks.
  Limit conclusions to the behavior verified. High coverage alone cannot establish correctness.
