"""Simulated billing for demonstrations. No payment provider, card, invoice or network request is involved.

`script` stands in for a provider. It writes numbered events to `billing_events`, each holding the whole
subscription. The application applies them separately to `workspace_plans`, as it would with a real provider, so a
repeated, late or interrupted delivery is safe: only an event newer than the last applied one changes anything.
"""
import time
import uuid
from dataclasses import asdict

from fastapi import HTTPException

from app.core.config import settings
from app.core.plans import SUBSCRIPTIONS, base_plan, plan_of
from app.services.account_service import database_path
from app.services.workspace_service import WorkspaceService

ACTIONS = (*SUBSCRIPTIONS, 'cancel', 'payment_failed', 'payment_succeeded', 'period_ended')
HISTORY = 10
NEW = {'plan': None, 'status': 'none', 'renews_as': None, 'period': 0}


def script(current, action):
    """The simulated provider's rules: the event name and the subscription after `action`, or None if it is not possible."""
    plan, status, renews_as = current['plan'], current['status'], current['renews_as']
    if plan is None:
        if action in SUBSCRIPTIONS:
            return 'subscription_started', {'plan': action, 'status': 'active', 'renews_as': action, 'period': current['period'] + 1}
        return None
    ranks = list(SUBSCRIPTIONS)
    if action in SUBSCRIPTIONS and status == 'active':
        if ranks.index(action) > ranks.index(plan):
            return 'subscription_upgraded', current | {'plan': action, 'renews_as': action}
        if action != renews_as:
            return 'renewal_resumed' if action == plan else 'downgrade_scheduled', current | {'renews_as': action}
    if action == 'cancel' and renews_as:
        return 'cancellation_scheduled', current | {'renews_as': None}
    if action == 'payment_failed' and status == 'active' and renews_as:
        return 'payment_failed', current | {'status': 'past_due'}
    if action == 'payment_succeeded' and status == 'past_due':
        return 'payment_succeeded', current | {'status': 'active'}
    if action == 'period_ended':
        if status == 'active' and renews_as:
            return 'subscription_renewed', current | {'plan': renews_as, 'period': current['period'] + 1}
        return 'subscription_ended', current | {'plan': None, 'status': 'ended', 'renews_as': None}
    return None


class BillingService(WorkspaceService):
    @staticmethod
    def _latest(db, workspace_id):
        row = db.execute('SELECT sequence,plan,status,renews_as,period FROM billing_events WHERE workspace_id=? ORDER BY sequence DESC LIMIT 1',
                         (workspace_id,)).fetchone()
        return (row['sequence'], {key: row[key] for key in NEW}) if row else (0, NEW)

    def emit(self, actor, action, version):
        """Record the provider's next event without applying it. `version` is the one the admin saw."""
        with self.connection() as db:
            self._require_admin(db, actor)
            sequence, current = self._latest(db, actor.workspace_id)
            if version != sequence:
                raise HTTPException(409, 'The plan has changed since you opened this page. Check it and try again.')
            result = script(current, action)
            if result is None:
                raise HTTPException(409, 'That is not possible with the current plan.')
            name, after = result
            event_id = str(uuid.uuid4())
            db.execute("""INSERT INTO billing_events (id,workspace_id,sequence,type,plan,status,renews_as,period,created_at)
                VALUES (?,?,?,?,?,?,?,?,?)""", (event_id, actor.workspace_id, sequence + 1, name, *(after[key] for key in NEW), time.time()))
            self.audit(db, f'simulated_{name}', actor=actor.user_id, workspace=actor.workspace_id)
        return event_id

    def deliver(self, event_id):
        """Apply one event. Safe to repeat, and safe in any order."""
        with self.connection() as db:
            event = db.execute('SELECT * FROM billing_events WHERE id=?', (event_id,)).fetchone()
            applied = db.execute("""UPDATE workspace_plans SET plan=?,status=?,renews_as=?,period=?,version=?
                WHERE workspace_id=? AND version<?""", (*(event[key] for key in NEW), event['sequence'], event['workspace_id'], event['sequence'])).rowcount
            db.execute('UPDATE billing_events SET outcome=? WHERE id=? AND outcome IS NULL', ('applied' if applied else 'superseded', event_id))

    def deliver_pending(self, workspace_id=None):
        """Finish deliveries that a crash interrupted: for every workspace at startup, or for one before its next change."""
        with self.connection(write=False) as db:
            pending = db.execute('SELECT id FROM billing_events WHERE outcome IS NULL AND workspace_id=COALESCE(?,workspace_id) ORDER BY workspace_id,sequence',
                                 (workspace_id,)).fetchall()
        for event in pending:
            self.deliver(event['id'])

    def act(self, actor, action, version):
        _require_enabled()
        self.deliver_pending(actor.workspace_id)
        self.deliver(self.emit(actor, action, version))
        return self.state(actor)

    def state(self, actor):
        _require_enabled()
        with self.connection(write=False) as db:
            self._require_admin(db, actor)
            row = db.execute('SELECT * FROM workspace_plans WHERE workspace_id=?', (actor.workspace_id,)).fetchone()
            events = db.execute('SELECT sequence,type,plan,renews_as,created_at FROM billing_events WHERE workspace_id=? ORDER BY sequence DESC LIMIT ?',
                                (actor.workspace_id, HISTORY)).fetchall()
            current = {key: row[key] for key in NEW}
            return {
                'simulated': True, 'version': row['version'], **current, 'current': plan_of(db, actor.workspace_id).name,
                'plans': [{'id': key, **asdict(plan)} for key, plan in ((None, base_plan(row['base'])), *SUBSCRIPTIONS.items())],
                'actions': [action for action in ACTIONS if script(current, action)],
                'events': [dict(event) for event in events],
            }


def _require_enabled():
    if not settings.SIMULATED_BILLING:
        raise HTTPException(404, 'Simulated billing is turned off on this server.')


def billing_service():
    return BillingService(database_path())
