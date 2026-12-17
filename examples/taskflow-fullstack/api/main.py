"""FastAPI entrypoint for TaskFlow backend."""

from fastapi import FastAPI

from core.config import load_settings
from services.billing import calculate_workspace_invoice
from services.task_service import TaskService

settings = load_settings()
service = TaskService(settings)
app = FastAPI(title=settings.app_name)


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health."""
    return {"status": "ok", "app": settings.app_name}


@app.post("/tasks")
def create_task(task_id: str, title: str, owner: str, priority: str = "medium") -> dict:
    """Create a task via HTTP API."""
    task = service.create_task(task_id=task_id, title=title, owner=owner, priority=priority)
    return {"id": task.id, "title": task.title, "priority": task.priority}


@app.get("/billing/preview")
def billing_preview(tier: str = "team", annual: bool = False) -> dict[str, float]:
    """Estimate current workspace invoice."""
    amount = calculate_workspace_invoice(list(service._tasks.values()), settings, tier, annual)
    return {"amount": amount}


def run() -> None:
    """CLI entrypoint."""
    print(f"Starting {settings.app_name}")


if __name__ == "__main__":
    run()
