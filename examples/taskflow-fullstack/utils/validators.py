"""Validation helpers for TaskFlow inputs."""

from models.task import Priority

VALID_PRIORITIES: set[str] = {"low", "medium", "high", "urgent"}


def validate_title(title: str) -> str:
    """Ensure task titles are non-empty and trimmed."""
    cleaned = title.strip()
    if not cleaned:
        raise ValueError("Task title cannot be empty")
    if len(cleaned) > 140:
        raise ValueError("Task title exceeds 140 characters")
    return cleaned


def normalize_priority(priority: str) -> Priority:
    lowered = priority.strip().lower()
    if lowered not in VALID_PRIORITIES:
        return "medium"
    return lowered  # type: ignore[return-value]
