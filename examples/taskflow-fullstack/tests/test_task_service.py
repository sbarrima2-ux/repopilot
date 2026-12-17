"""Unit tests for TaskService and validators."""

from core.config import Settings
from services.task_service import TaskService


def test_create_and_complete_task() -> None:
    """Verify task creation and completion summary."""
    svc = TaskService(Settings())
    task = svc.create_task("t-1", "  Build map  ", "alice", "urgent")
    assert task.title == "Build map"
    summary = svc.summarize()
    assert summary.total == 1
    assert summary.urgent == 1
    svc.complete_task("t-1")
    assert svc.summarize().completed == 1
