"""Domain models for TaskFlow."""

from dataclasses import dataclass, field
from typing import Literal

Priority = Literal["low", "medium", "high", "urgent"]


@dataclass
class Task:
    """Represents a single work item."""

    id: str
    title: str
    owner: str
    priority: Priority = "medium"
    completed: bool = False
    tags: list[str] = field(default_factory=list)


@dataclass
class WorkspaceSummary:
    """Aggregated workspace counts."""

    total: int
    completed: int
    urgent: int
