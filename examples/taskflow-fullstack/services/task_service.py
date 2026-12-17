"""Core business logic for managing tasks."""

from core.config import Settings
from models.task import Task, WorkspaceSummary
from utils.validators import normalize_priority, validate_title


class TaskService:
    """In-memory task service with validation and summary reporting."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._tasks: dict[str, Task] = {}

    def create_task(self, task_id: str, title: str, owner: str, priority: str = "medium") -> Task:
        """Create and store a validated task."""
        if len(self._tasks) >= self.settings.max_tasks_per_user:
            raise RuntimeError("Maximum task limit reached")
        clean_title = validate_title(title)
        norm_priority = normalize_priority(priority)
        task = Task(id=task_id, title=clean_title, owner=owner, priority=norm_priority)
        self._tasks[task_id] = task
        return task

    def complete_task(self, task_id: str) -> Task:
        """Mark an existing task as completed."""
        if task_id not in self._tasks:
            raise KeyError(f"Unknown task: {task_id}")
        self._tasks[task_id].completed = True
        return self._tasks[task_id]

    def summarize(self) -> WorkspaceSummary:
        """Compute aggregate counts across all stored tasks."""
        total = len(self._tasks)
        completed = sum(1 for t in self._tasks.values() if t.completed)
        urgent = sum(1 for t in self._tasks.values() if t.priority == "urgent" and not t.completed)
        return WorkspaceSummary(total=total, completed=completed, urgent=urgent)
