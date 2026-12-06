## Code Quality and Review

### 1. Development Environment

- Agents must activate the project environment before running Python, CryoXplorer, tests, or review tools:

  ```bash
  source /home/taokuijun/.Structure-search/bin/activate
  ```

- Run activation in the same shell as the project command. Repeat it for each fresh shell invocation
  because activation does not carry over between tool calls.
- Run code quality and review tools from the active project-specific Python environment.
- Do not use global Python environments or unrelated project environments.
- Prefer tools and versions already declared in the project's dependency configuration.
- Do not install additional tools or modify tool configurations without following the Open-Source Reuse and Dependency Management approval process.
- If a recommended tool is unavailable, report it rather than silently skipping the requirement or installing it.

### 2. Static Analysis and Code Quality

Use the following tools when they are installed and configured in the project:

- **Ruff**: Check Python code style, common programming errors, and formatting.
- **Pyright**: Check type correctness, function interfaces, and potential type-related defects.
- **Bandit**: Identify potential security issues in Python code.
- **SonarQube**: Perform broader code quality analysis, including code complexity, duplication, and potential defects.

Use the project's existing configuration and scope checks to the affected files or modules whenever practical. Do not introduce unnecessary configuration changes or reformat unrelated code.

### 3. Dependency Security

- Use **pip-audit** to check known vulnerabilities in Python dependencies when dependency declarations or lock files change, or when explicitly requested.
- Review newly introduced dependencies for maintenance status, known vulnerabilities, compatibility, and dependency overhead.
- Do not automatically upgrade or replace existing dependencies to resolve unrelated security warnings.

### 4. Automated Testing and Coverage

- Use **pytest** for automated testing and **pytest-cov** for test coverage analysis.
- Add or update tests for new functionality, bug fixes, and behavior changes.
- Prioritize tests covering the modified functionality and its directly affected interfaces.
- Use integration or regression tests when changes affect shared modules, public APIs, workflows, or multiple backends.
- Use mutation testing tools such as **mutmut** only when evaluating the effectiveness of existing tests is necessary.
- Do not treat a high coverage percentage as proof of correctness.

### 5. Review Before Completion

Before completing an implementation task:

- Inspect the complete Git diff, including staged and unstaged changes.
- Check for logical errors, edge cases, incorrect assumptions, and unintended side effects.
- Check public API compatibility, cross-module dependencies, and backend-specific behavior.
- Check file handling, path handling, data integrity, resource cleanup, and error handling where relevant.
- Check whether the tests adequately cover the changed behavior.
- Do not modify unrelated user changes or hide existing failures.

For changes involving shared interfaces or core workflows, review all affected execution paths and backends rather than testing only the modified file.

### 6. Validation Strategy

Select checks according to the scope and risk of the change:

- **Small changes**: Run Ruff and relevant unit tests.
- **Module-level changes**: Run Ruff, Pyright where applicable, relevant tests, and Bandit where security is relevant.
- **Core workflow or architecture changes**: Run applicable static analysis, integration tests, and cross-backend regression tests.
- **Dependency changes**: Run dependency security checks and relevant installation/import tests.
- **Explicit security or comprehensive review requests**: Run all applicable configured security and quality checks.

Do not run expensive or unrelated checks without a reason. Broaden validation when failures, cross-module impact, or unresolved uncertainty justify it.

### 7. Review Report

Include the following information in the final implementation report:

1. **Review scope**: Files, modules, and interfaces examined.
2. **Tools and commands**: Actual tools and commands executed.
3. **Static analysis results**: Issues found and their severity.
4. **Test results**: Passed, failed, and skipped tests, including coverage when measured.
5. **Code review findings**: Identified defects, potential risks, and unresolved concerns.
6. **Limitations**: Checks not performed and the reasons.

Clearly distinguish between checks that passed, checks that failed, checks that were skipped, and checks that were not available.

Never claim that code is fully verified merely because static analysis or a limited set of tests passed.
