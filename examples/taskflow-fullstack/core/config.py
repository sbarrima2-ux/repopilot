"""Application configuration for TaskFlow."""

import os


class Settings:
    """Runtime settings loaded from environment variables."""

    def __init__(self) -> None:
        self.app_name = os.getenv("TASKFLOW_NAME", "TaskFlow")
        self.max_tasks_per_user = int(os.getenv("TASKFLOW_MAX_TASKS", "500"))
        self.enable_billing = os.getenv("TASKFLOW_BILLING", "true").lower() == "true"


def load_settings() -> Settings:
    """Return a freshly loaded Settings instance."""
    return Settings()
