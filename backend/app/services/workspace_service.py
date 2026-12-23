"""Workspace membership, roles and invitations. Every change rechecks the acting admin in its own transaction."""
import asyncio
import secrets
import time

from fastapi import HTTPException

from app.core import passwords
from app.core.account_schema import INVITATION_SECONDS, hash_token, normalize_email
from app.core.identity import Member
from app.core.permissions import MANAGE, ROLE_PERMISSIONS
from app.services.account_service import IDLE_SECONDS, INVALID_LINK, AccountService
from app.services.conversation_service import erase_member_conversations

MAX_PENDING_INVITATIONS = 100
LAST_ADMIN = 'A workspace needs at least one active admin. Make someone else an admin first.'


def clean_name(value, label):
    name = ' '.join(value.split())
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise HTTPException(422, f'{label} must have 1 to 80 characters.')
    return name


class WorkspaceService(AccountService):
    def member(self, session, workspace_id):
        """Who this is in one workspace right now, or None. Also fails once the session or account ends."""
        now = int(time.time())
        with self.connection(write=False) as db:
            row = db.execute("""SELECT m.role FROM memberships m JOIN workspaces w ON w.id=m.workspace_id AND w.status='active'
                JOIN users u ON u.id=m.user_id AND u.status='active' JOIN sessions s ON s.user_id=u.id
                WHERE m.workspace_id=? AND s.token_hash=? AND s.expires_at>? AND s.last_used_at>? AND s.revoked_at IS NULL""",
                (workspace_id, session.token_hash, now, now - IDLE_SECONDS)).fetchone()
        return Member(workspace_id, session.user_id, row['role']) if row else None

    def workspaces(self, session):
        with self.connection(write=False) as db:
            return [dict(row) for row in db.execute("""SELECT w.id,w.name,m.role FROM memberships m JOIN workspaces w ON w.id=m.workspace_id
                WHERE m.user_id=? AND w.status='active' ORDER BY w.name,w.id""", (session.user_id,))]

    @staticmethod
    def _role(db, workspace_id, user_id):
        row = db.execute('SELECT role FROM memberships WHERE workspace_id=? AND user_id=?', (workspace_id, user_id)).fetchone()
        return row['role'] if row else None

    def _require_admin(self, db, actor):
        if MANAGE not in ROLE_PERMISSIONS.get(self._role(db, actor.workspace_id, actor.user_id), ()):
            raise HTTPException(403, 'Only a workspace admin can do this.')

    @staticmethod
    def _keep_an_admin(db, workspace_id, leaving):
        if not db.execute("""SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id AND u.status='active'
                WHERE m.workspace_id=? AND m.role='admin' AND m.user_id!=?""", (workspace_id, leaving)).fetchone():
            raise HTTPException(409, LAST_ADMIN)

    def rename(self, actor, name):
        name = clean_name(name, 'The workspace name')
        with self.connection() as db:
            self._require_admin(db, actor)
            db.execute('UPDATE workspaces SET name=? WHERE id=?', (name, actor.workspace_id))
            self.audit(db, 'workspace_renamed', actor=actor.user_id, workspace=actor.workspace_id)
        return {'id': actor.workspace_id, 'name': name}

    def members(self, actor):
        with self.connection(write=False) as db:
            self._require_admin(db, actor)
            return [dict(row) for row in db.execute("""SELECT u.id,u.email,u.display_name,u.status,m.role FROM memberships m
                JOIN users u ON u.id=m.user_id WHERE m.workspace_id=? ORDER BY u.display_name,u.id""", (actor.workspace_id,))]

    def set_role(self, actor, user_id, role):
        with self.connection() as db:
            self._require_admin(db, actor)
            current = self._role(db, actor.workspace_id, user_id)
            if current is None:
                raise HTTPException(404, 'Member not found.')
            if current == role:
                return
            if current == 'admin':
                self._keep_an_admin(db, actor.workspace_id, user_id)
                self._withdraw_invitations(db, actor.workspace_id, user_id)
            db.execute('UPDATE memberships SET role=? WHERE workspace_id=? AND user_id=?', (role, actor.workspace_id, user_id))
            self.audit(db, 'role_changed', actor=actor.user_id, subject=user_id, workspace=actor.workspace_id, role=role)

    def remove(self, actor, user_id):
        """An admin removes anyone; everyone may remove themselves."""
        with self.connection() as db:
            if user_id != actor.user_id:
                self._require_admin(db, actor)
            current = self._role(db, actor.workspace_id, user_id)
            if current is None:
                raise HTTPException(404, 'Member not found.')
            if current == 'admin':
                self._keep_an_admin(db, actor.workspace_id, user_id)
            self._withdraw_invitations(db, actor.workspace_id, user_id)
            erase_member_conversations(db, actor.workspace_id, user_id)
            db.execute('DELETE FROM memberships WHERE workspace_id=? AND user_id=?', (actor.workspace_id, user_id))
            self.audit(db, 'member_left' if user_id == actor.user_id else 'member_removed', actor=actor.user_id,
                       subject=user_id, workspace=actor.workspace_id, role=current)

    @staticmethod
    def _withdraw_invitations(db, workspace_id, user_id):
        # Someone who is no longer an admin must not bring people in through links they made earlier.
        db.execute("DELETE FROM one_time_links WHERE purpose='invitation' AND workspace_id=? AND created_by=? AND used_at IS NULL",
                   (workspace_id, user_id))

    def invite(self, actor, email, role):
        """Returns the raw token once. The admin shares the link privately."""
        try:
            email = normalize_email(email)
        except ValueError:
            raise HTTPException(422, 'Enter a valid email address.') from None
        now, token = int(time.time()), secrets.token_urlsafe(32)
        with self.connection() as db:
            self._require_admin(db, actor)
            if db.execute('SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.workspace_id=? AND u.email=?',
                          (actor.workspace_id, email)).fetchone():
                raise HTTPException(409, 'That person is already a member.')
            db.execute("DELETE FROM one_time_links WHERE purpose='invitation' AND used_at IS NULL AND (expires_at<=? OR (workspace_id=? AND email=?))",
                       (now, actor.workspace_id, email))
            if db.execute("SELECT COUNT(*) FROM one_time_links WHERE purpose='invitation' AND used_at IS NULL AND workspace_id=?",
                          (actor.workspace_id,)).fetchone()[0] >= MAX_PENDING_INVITATIONS:
                raise HTTPException(409, 'Too many open invitations. Cancel some first.')
            db.execute("""INSERT INTO one_time_links (token_hash,purpose,email,workspace_id,role,created_by,created_at,expires_at)
                VALUES (?,'invitation',?,?,?,?,?,?)""",
                (hash_token(token), email, actor.workspace_id, role, actor.user_id, now, now + INVITATION_SECONDS))
            self.audit(db, 'member_invited', actor=actor.user_id, workspace=actor.workspace_id, role=role)
        return {'id': hash_token(token), 'email': email, 'role': role, 'expires_at': now + INVITATION_SECONDS, 'token': token}

    def invitations(self, actor):
        with self.connection(write=False) as db:
            self._require_admin(db, actor)
            return [dict(row) for row in db.execute("""SELECT token_hash AS id,email,role,expires_at FROM one_time_links
                WHERE purpose='invitation' AND workspace_id=? AND used_at IS NULL AND expires_at>? ORDER BY created_at,token_hash""",
                (actor.workspace_id, int(time.time())))]

    def cancel_invitation(self, actor, invitation_id):
        with self.connection() as db:
            self._require_admin(db, actor)
            if not db.execute("DELETE FROM one_time_links WHERE token_hash=? AND purpose='invitation' AND workspace_id=? AND used_at IS NULL",
                              (invitation_id, actor.workspace_id)).rowcount:
                raise HTTPException(404, 'Invitation not found.')
            self.audit(db, 'invitation_cancelled', actor=actor.user_id, workspace=actor.workspace_id)

    def _invitation(self, db, token):
        link = db.execute("""SELECT l.*,w.name AS workspace_name FROM one_time_links l
            JOIN workspaces w ON w.id=l.workspace_id AND w.status='active'
            JOIN memberships m ON m.workspace_id=l.workspace_id AND m.user_id=l.created_by AND m.role='admin'
            JOIN users a ON a.id=l.created_by AND a.status='active'
            WHERE l.token_hash=? AND l.purpose='invitation' AND l.used_at IS NULL AND l.expires_at>?""",
            (hash_token(token), int(time.time()))).fetchone()
        if link is None:
            raise HTTPException(400, INVALID_LINK)
        return link

    def invitation(self, token):
        with self.connection(write=False) as db:
            link = self._invitation(db, token)
            known = db.execute('SELECT 1 FROM users WHERE email=?', (link['email'],)).fetchone()
        return {'workspace': link['workspace_name'], 'email': link['email'], 'role': link['role'], 'has_account': known is not None}

    def _join(self, db, link, user_id):
        now = int(time.time())
        db.execute('UPDATE one_time_links SET used_at=? WHERE token_hash=?', (now, link['token_hash']))
        db.execute('INSERT INTO memberships VALUES (?,?,?,?)', (link['workspace_id'], user_id, link['role'], now))
        self.audit(db, 'invitation_accepted', actor=user_id, subject=user_id, workspace=link['workspace_id'], role=link['role'])

    async def accept_as_new_person(self, token, display_name, password):
        """Only for emails without an account: an admin's link must never set an existing person's password."""
        details = await asyncio.to_thread(self.invitation, token)
        if details['has_account']:
            raise HTTPException(409, 'An account already uses this email. Sign in first, then open the invitation again.')
        display_name = clean_name(display_name, 'Your name')
        passwords.check_new_password(password, details['email'])
        hashed = await passwords.run(passwords.hash_password, password)
        await asyncio.to_thread(self._create_and_join, token, display_name, hashed)

    def _create_and_join(self, token, display_name, hashed):
        import uuid
        now, user_id = int(time.time()), str(uuid.uuid4())
        with self.connection() as db:
            link = self._invitation(db, token)
            if db.execute('SELECT 1 FROM users WHERE email=?', (link['email'],)).fetchone():
                raise HTTPException(409, 'An account already uses this email. Sign in first, then open the invitation again.')
            db.execute("INSERT INTO users (id,email,display_name,password_hash,status,created_at,updated_at) VALUES (?,?,?,?,'active',?,?)",
                       (user_id, link['email'], display_name, hashed, now, now))
            self._join(db, link, user_id)

    def accept_as_member(self, session, token):
        with self.connection() as db:
            link = self._invitation(db, token)
            if link['email'] != session.email:
                raise HTTPException(403, 'This invitation is for a different email address.')
            if self._role(db, link['workspace_id'], session.user_id):
                raise HTTPException(409, 'You are already a member of this workspace.')
            self._join(db, link, session.user_id)
        return {'id': link['workspace_id'], 'name': link['workspace_name'], 'role': link['role']}


def workspace_service():
    from app.services.account_service import database_path
    return WorkspaceService(database_path())
