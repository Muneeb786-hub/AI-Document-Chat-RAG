"""Schema 3: accounts, workspaces and workspace-owned documents. Importing this never opens a database."""
import hashlib
import re
import unicodedata

TOKEN_SCHEMA = 2
ACCOUNT_SCHEMA = 3
# Accounts stay off until workspaces, roles and the interface are complete.
ACCOUNTS_AVAILABLE = False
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
