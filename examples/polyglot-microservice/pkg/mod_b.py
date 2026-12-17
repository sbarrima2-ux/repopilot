"""Module B closing a cycle with Module A."""

from pkg.mod_a import helper_a


def helper_b(value: int) -> int:
    """Delegate back to helper_a."""
    if value <= 0:
        return 1
    return helper_a(value - 1)
