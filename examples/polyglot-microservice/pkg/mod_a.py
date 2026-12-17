"""Module A with an intentional circular dependency on Module B for cycle testing."""

from pkg.mod_b import helper_b


def helper_a(value: int) -> int:
    """Delegate to helper_b when positive."""
    if value <= 0:
        return 0
    return helper_b(value - 1) + 1
