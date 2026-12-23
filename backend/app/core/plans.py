"""Demonstration plans. Prices are only shown: nothing is ever charged, and a plan never turns on paid AI calls."""
from dataclasses import dataclass

from app.core.config import settings


@dataclass(frozen=True)
class Plan:
    name: str
    demo_price_usd: int
    questions: int
    documents: int
    storage_mb: int


FREE = Plan('Free', 0, 50, 10, 50)
SUBSCRIPTIONS = {'pro': Plan('Pro', 15, 500, 100, 500), 'team': Plan('Team', 39, 2000, 400, 2000)}  # Lowest first.


def base_plan(base):
    """What a workspace has without a subscription. 'original' keeps the server's own limits, as before plans existed."""
    if base == 'original':
        return Plan('Original limits', 0, settings.WORKSPACE_MONTHLY_QUESTIONS, settings.WORKSPACE_MAX_DOCUMENTS, settings.WORKSPACE_MAX_STORAGE_MB)
    return FREE


def plan_of(db, workspace_id):
    """Read inside the transaction that uses the limits, so a plan change and a new question cannot overlap."""
    if not settings.SIMULATED_BILLING:
        return base_plan('original')
    row = db.execute('SELECT base,plan FROM workspace_plans WHERE workspace_id=?', (workspace_id,)).fetchone()
    base, plan = row if row else ('free', None)
    return SUBSCRIPTIONS[plan] if plan else base_plan(base)
