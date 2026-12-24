"""Accounts, workspaces, workspace-owned documents, saved conversations, question counts and simulated plans. Importing this never opens a database."""
import hashlib
import re
import unicodedata

TOKEN_SCHEMA = 2
ACCOUNT_SCHEMA = 6
FIRST_ACCOUNT_SCHEMA = 3  # `python -m operations.accounts upgrade` adds saved conversations (4), question counts (5) and plans (6).
INVITATION_SECONDS = 72 * 3600

ACCOUNT_TABLES = (
    """CREATE TABLE users (
        id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        password_hash TEXT,
        status TEXT NOT NULL CHECK(status IN ('invited','active','disabled')),
        email_verified INTEGER NOT NULL DEFAULT 0 CHECK(email_verified IN (0,1)),
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        CHECK(status != 'active' OR password_hash IS NOT NULL))""",
    """CREATE TABLE workspaces (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('active','archived')),
        created_at INTEGER NOT NULL)""",
    """CREATE TABLE memberships (
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        user_id TEXT NOT NULL REFERENCES users(id),
        role TEXT NOT NULL CHECK(role IN ('reader','editor','admin')),
        created_at INTEGER NOT NULL,
        PRIMARY KEY(workspace_id,user_id))""",
    'CREATE INDEX memberships_user ON memberships(user_id)',
    """CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id),
        created_at INTEGER NOT NULL,
        last_used_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        revoked_at INTEGER)""",
    'CREATE INDEX sessions_user ON sessions(user_id)',
    """CREATE TABLE one_time_links (
        token_hash TEXT PRIMARY KEY,
        purpose TEXT NOT NULL CHECK(purpose IN ('invitation','activation','password_reset')),
        email TEXT NOT NULL,
        workspace_id TEXT REFERENCES workspaces(id),
        role TEXT CHECK(role IN ('reader','editor','admin')),
        created_by TEXT REFERENCES users(id),
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        used_at INTEGER,
        CHECK((purpose = 'invitation') = (workspace_id IS NOT NULL)),
        CHECK((purpose = 'invitation') = (role IS NOT NULL)))""",
    'CREATE INDEX one_time_links_email ON one_time_links(email)',
    # No foreign keys: history must outlive the records it describes.
    """CREATE TABLE audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        occurred_at INTEGER NOT NULL,
        action TEXT NOT NULL,
        actor_user_id TEXT,
        subject_user_id TEXT,
        workspace_id TEXT,
        role TEXT)""",
)

DOCUMENT_TABLES = (
    """CREATE TABLE documents (
        id TEXT PRIMARY KEY,
        status TEXT NOT NULL CHECK(status IN ('processing','ready','error','deleting','deleted')),
        index_name TEXT NOT NULL,
        payload TEXT NOT NULL,
        cleanup_pending INTEGER NOT NULL CHECK(cleanup_pending IN (0,1)),
        updated_at TEXT NOT NULL,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        created_by TEXT NOT NULL REFERENCES users(id))""",
    'CREATE INDEX documents_status ON documents(status)',
    'CREATE INDEX documents_workspace ON documents(workspace_id,status,index_name)',
    """CREATE TABLE feedback (
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        user_id TEXT NOT NULL REFERENCES users(id),
        message_id TEXT NOT NULL,
        answer_sha256 TEXT NOT NULL,
        rating TEXT NOT NULL CHECK(rating IN ('up','down')),
        updated_at REAL NOT NULL,
        PRIMARY KEY(workspace_id,user_id,message_id))""",
    """CREATE TABLE feedback_sources (
        workspace_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        message_id TEXT NOT NULL,
        doc_id TEXT NOT NULL,
        PRIMARY KEY(workspace_id,user_id,message_id,doc_id))""",
    'CREATE INDEX feedback_document ON feedback_sources(doc_id)',
    'CREATE INDEX feedback_expiry ON feedback(updated_at)',
)

# Private to one person in one workspace. Deleting a conversation deletes its turns.
CONVERSATION_TABLES = (
    """CREATE TABLE conversations (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        user_id TEXT NOT NULL REFERENCES users(id),
        title TEXT NOT NULL,
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL)""",
    'CREATE INDEX conversations_person ON conversations(workspace_id,user_id,updated_at)',
    # searched_for is the rewritten follow-up, when one was used. A NULL answer was erased with a document it quoted.
    """CREATE TABLE conversation_turns (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        question TEXT NOT NULL,
        searched_for TEXT,
        answer TEXT,
        sources TEXT NOT NULL,
        selected_documents TEXT NOT NULL,
        mode TEXT NOT NULL CHECK(mode IN ('live','demo')),
        created_at REAL NOT NULL,
        UNIQUE(conversation_id,position),
        CHECK(answer IS NOT NULL OR sources='[]'))""",
    """CREATE TABLE turn_documents (
        turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
        doc_id TEXT NOT NULL REFERENCES documents(id),
        PRIMARY KEY(turn_id,doc_id))""",
    'CREATE INDEX turn_documents_document ON turn_documents(doc_id)',
)

# One row per live question, without its text or who asked it. A repeated request keeps its key, so it counts once.
QUESTION_TABLES = (
    """CREATE TABLE question_uses (
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        request_key TEXT NOT NULL,
        attempt TEXT NOT NULL,
        month TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','counted','released')),
        started_at REAL NOT NULL,
        PRIMARY KEY(workspace_id,request_key))""",
    'CREATE INDEX question_uses_month ON question_uses(workspace_id,month,state)',
)

# Simulated billing. `base` is what a workspace has without a subscription; 'original' keeps the server's own limits.
PLAN_TABLES = (
    """CREATE TABLE workspace_plans (
        workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id),
        base TEXT NOT NULL CHECK(base IN ('original','free')),
        plan TEXT CHECK(plan IN ('pro','team')),
        status TEXT NOT NULL DEFAULT 'none' CHECK(status IN ('none','active','past_due','ended')),
        renews_as TEXT CHECK(renews_as IN ('pro','team')),
        period INTEGER NOT NULL DEFAULT 0,
        version INTEGER NOT NULL DEFAULT 0,
        CHECK((plan IS NOT NULL) = (status IN ('active','past_due'))))""",
    # Each event holds the whole subscription after it. outcome is NULL until the event is delivered.
    """CREATE TABLE billing_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        sequence INTEGER NOT NULL,
        type TEXT NOT NULL,
        plan TEXT,
        status TEXT NOT NULL,
        renews_as TEXT,
        period INTEGER NOT NULL,
        created_at REAL NOT NULL,
        outcome TEXT CHECK(outcome IN ('applied','superseded')),
        UNIQUE(workspace_id,sequence))""",
)


def normalize_email(value):
    """One stored spelling per address, so uniqueness cannot be bypassed with case or spacing."""
    if not isinstance(value, str):
        raise ValueError('Email addresses must be text')
    email = unicodedata.normalize('NFKC', value).strip().lower()
    if len(email) > 254 or not email.isprintable() or not re.fullmatch(r'[^\s@<>"]{1,64}@[^\s@<>"]+\.[^\s@<>".]+', email):
        raise ValueError('Invalid email address')
    return email


def hash_token(token):
    """Tokens carry 256 random bits, so a fast hash is enough; passwords must not use this."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()
