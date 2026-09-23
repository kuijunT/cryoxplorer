## Code formatting

- Prefer compact code formatting.
- Avoid unnecessary line breaks.
- Target a maximum line length of 120 characters.
- Keep function calls on a single line when they fit within 120 characters.
- Keep short lists, dictionaries, tuples, and function arguments on a single line.
- Do not place every function argument on a separate line unless necessary for readability or line length.
- Do not aggressively wrap boolean expressions or chained method calls.
- Preserve the existing formatting style of surrounding code.
- Do not reformat unrelated code while making changes.

## Function Design Rules

- Functions shorter than 20 lines do not need splitting.
- Use private functions (_) only for parsing, conversion, and validation helpers.
- Public workflow functions should have clear names:
  - generate_structure()
  - optimize_structure()
  - evaluate_structure()
- Avoid excessive abstraction.
- Modify code only inside:
  `/home/taokuijun/airss-benchmark/`

## Documentation Rules

When a change introduces persistent project knowledge, update the related documentation in:

`/home/taokuijun/airss-benchmark/docs/`

Update:

- `architecture-evolution.md`
  - architecture
  - module boundaries
  - data flow
  - workflow design
  - major design decisions

- `troubleshooting-fixes.md`
  - reproducible bugs
  - runtime/configuration issues
  - environment problems

  Record:
  - symptom
  - evidence
  - root cause
  - fix
  - verification
  - remaining risks

- `module-change-history.md`
  - API/schema changes
  - CLI arguments
  - default behavior
  - output format
  - module responsibilities

  Record:
  - date/task ID
  - affected files
  - change summary
  - compatibility impact

Do not document:
- formatting-only changes
- comments
- temporary debugging

Keep records concise and reusable.

## Task Completion Checklist

Before finishing:

1. Verify the code change.
2. Run relevant tests or validation.
3. Check whether docs need updates.
4. Update docs if required.
5. Summarize modified files and documentation changes.