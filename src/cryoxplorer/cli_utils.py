"""Shared error boundary for console entry points."""

from __future__ import annotations

import functools
import sys
from collections.abc import Callable

CLI_ERRORS = (OSError, RuntimeError, ValueError)


def cli_errors[**P, R](main: Callable[P, R]) -> Callable[P, R | int]:
    """Report expected operational failures on stderr and return exit code 1."""

    @functools.wraps(main)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R | int:
        try:
            return main(*args, **kwargs)
        except CLI_ERRORS as error:
            print(f"error: {error}", file=sys.stderr)
            return 1

    return wrapper
