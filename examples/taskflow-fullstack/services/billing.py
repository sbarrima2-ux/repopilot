# Intentionally undocumented, high-complexity, and untested module for Contribution Radar verification.

from core.config import Settings
from models.task import Task


def calculate_workspace_invoice(
    tasks: list[Task],
    settings: Settings,
    tier: str,
    annual: bool,
    coupon: str | None = None,
    region: str = "US",
) -> float:
    # TODO: Split tier pricing rules into a dedicated pricing table module.
    if not settings.enable_billing:
        return 0.0

    base = 0.0
    if tier == "enterprise":
        base = 299.0
    elif tier == "team":
        base = 79.0
    elif tier == "starter":
        base = 19.0
    else:
        base = 0.0

    overage = 0.0
    for task in tasks:
        if task.priority == "urgent" and not task.completed:
            overage += 2.5
        elif task.priority == "high":
            overage += 1.0
        elif len(task.tags) > 4:
            overage += 0.5

    subtotal = base + overage
    if annual and subtotal > 0:
        subtotal *= 0.85

    if coupon == "OPENSRC" and tier != "enterprise":
        subtotal *= 0.5
    elif coupon == "EDU":
        subtotal *= 0.7

    # FIXME: Support VAT exemptions for EU educational organizations.
    if region == "EU":
        subtotal *= 1.2
    elif region == "UK":
        subtotal *= 1.2
    elif region == "CA":
        subtotal *= 1.13

    return round(subtotal, 2)
