"""Saved conversations. Answers are verbatim quotes, so each saved answer is another copy of document text."""
import json
import time
import uuid

from fastapi import HTTPException

from app.services.account_service import AccountService, clean_name, database_path

NEW = 'new'  # In place of a conversation ID: start one with this question.
MAX_CONVERSATIONS, MAX_TURNS, TITLE_LENGTH, EARLIER_QUESTIONS = 200, 200, 80, 3


def erase_quotes(db, doc_id):
    """Remove every saved answer that quotes a document. Runs in the transaction that starts its deletion."""
    quoting = 'SELECT turn_id FROM turn_documents WHERE doc_id=?'
    db.execute(f"UPDATE conversation_turns SET answer=NULL,sources='[]' WHERE id IN ({quoting})", (doc_id,))
    db.execute(f'DELETE FROM turn_documents WHERE turn_id IN ({quoting})', (doc_id,))


def _erase(db, condition, *values):
    """Delete the matching conversations with their turns and the person's votes on those turns."""
    for table in ('feedback', 'feedback_sources'):
        db.execute(f"""DELETE FROM {table} WHERE (workspace_id,user_id,message_id) IN (SELECT c.workspace_id,c.user_id,t.id
            FROM conversation_turns t JOIN conversations c ON c.id=t.conversation_id WHERE {condition})""", values)
    return db.execute(f'DELETE FROM conversations AS c WHERE {condition}', values).rowcount  # Turns cascade.


def erase_member_conversations(db, workspace_id, user_id):
    """Nobody else may read these, so they go when the person loses the workspace."""
    _erase(db, 'c.workspace_id=? AND c.user_id=?', workspace_id, user_id)


class ConversationService(AccountService):
    """Every query names the person and the workspace; anything else is reported as not found."""

    @staticmethod
    def _owned(db, member, conversation_id):
        row = db.execute('SELECT * FROM conversations WHERE id=? AND workspace_id=? AND user_id=?',
                         (conversation_id, member.workspace_id, member.user_id)).fetchone()
        if row is None:
            raise HTTPException(404, 'Conversation not found.')
        return row

    def _check_room(self, db, member, conversation_id):
        if conversation_id == NEW:
            if db.execute('SELECT COUNT(*) FROM conversations WHERE workspace_id=? AND user_id=?',
                          (member.workspace_id, member.user_id)).fetchone()[0] >= MAX_CONVERSATIONS:
                raise HTTPException(409, f'You have {MAX_CONVERSATIONS} saved conversations here. Delete one to start another.')
            return
        self._owned(db, member, conversation_id)
        if db.execute('SELECT COUNT(*) FROM conversation_turns WHERE conversation_id=?', (conversation_id,)).fetchone()[0] >= MAX_TURNS:
            raise HTTPException(409, 'This conversation is full. Start a new one.')

    def check(self, member, conversation_id):
        """Refuse before searching or contacting a provider, instead of after."""
        with self.connection(write=False) as db:
            self._check_room(db, member, conversation_id)

    def earlier_questions(self, member, conversation_id):
        """The latest questions, oldest first, as typed. Never answers: they quote documents, which may contain instructions."""
        with self.connection(write=False) as db:
            self._owned(db, member, conversation_id)
            rows = db.execute('SELECT question FROM conversation_turns WHERE conversation_id=? ORDER BY position DESC LIMIT ?',
                              (conversation_id, EARLIER_QUESTIONS)).fetchall()
        return [row['question'] for row in reversed(rows)]

    def save(self, member, conversation_id, question, selected, response, mode, searched_for=None):
        """Store one checked answer. The person and every quoted document must still be there."""
        now, turn_id = time.time(), str(uuid.uuid4())
        quoted = sorted({citation.doc_id for citation in response.citations})
        with self.connection() as db:
            if not db.execute("""SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id AND u.status='active'
                    WHERE m.workspace_id=? AND m.user_id=?""", (member.workspace_id, member.user_id)).fetchone():
                raise HTTPException(404, 'You no longer have access to this workspace.')
            self._check_room(db, member, conversation_id)
            for doc_id in quoted:
                if not db.execute("SELECT 1 FROM documents WHERE id=? AND workspace_id=? AND status='ready'", (doc_id, member.workspace_id)).fetchone():
                    raise HTTPException(409, 'A source document changed while the answer was prepared. Please ask again.')
            if conversation_id == NEW:
                conversation_id = str(uuid.uuid4())
                title = ' '.join(question.split())
                title = title if len(title) <= TITLE_LENGTH else title[:TITLE_LENGTH - 1].rstrip() + '…'
                db.execute('INSERT INTO conversations VALUES (?,?,?,?,?,?)', (conversation_id, member.workspace_id, member.user_id, title, now, now))
            else:
                db.execute('UPDATE conversations SET updated_at=? WHERE id=?', (now, conversation_id))
            position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM conversation_turns WHERE conversation_id=?', (conversation_id,)).fetchone()[0]
            db.execute("""INSERT INTO conversation_turns (id,conversation_id,position,question,answer,sources,selected_documents,mode,created_at,searched_for)
                VALUES (?,?,?,?,?,?,?,?,?,?)""", (turn_id, conversation_id, position, question, response.answer,
                json.dumps([citation.model_dump() for citation in response.citations]), json.dumps(selected or []), mode, now, searched_for))
            db.executemany('INSERT INTO turn_documents VALUES (?,?)', [(turn_id, doc_id) for doc_id in quoted])
        return {'conversation_id': conversation_id, 'turn_id': turn_id}

    def list(self, member):
        with self.connection(write=False) as db:
            return [dict(row) for row in db.execute("""SELECT id,title,created_at,updated_at FROM conversations
                WHERE workspace_id=? AND user_id=? ORDER BY updated_at DESC,id""", (member.workspace_id, member.user_id))]

    def get(self, member, conversation_id):
        with self.connection(write=False) as db:
            row = self._owned(db, member, conversation_id)
            turns = [dict(turn) for turn in db.execute("""SELECT t.id,t.question,t.searched_for,t.answer,t.sources,t.selected_documents,
                t.mode,t.created_at,f.rating FROM conversation_turns t
                LEFT JOIN feedback f ON f.workspace_id=? AND f.user_id=? AND f.message_id=t.id
                WHERE t.conversation_id=? ORDER BY t.position""", (member.workspace_id, member.user_id, conversation_id))]
        for turn in turns:
            turn['sources'], turn['selected_documents'] = json.loads(turn['sources']), json.loads(turn['selected_documents'])
        return {key: row[key] for key in ('id', 'title', 'created_at', 'updated_at')} | {'turns': turns}

    def rename(self, member, conversation_id, title):
        title = clean_name(title, 'The title')
        with self.connection() as db:
            self._owned(db, member, conversation_id)
            db.execute('UPDATE conversations SET title=? WHERE id=?', (title, conversation_id))
        return {'id': conversation_id, 'title': title}

    def delete(self, member, conversation_id):
        with self.connection() as db:
            if not _erase(db, 'c.id=? AND c.workspace_id=? AND c.user_id=?', conversation_id, member.workspace_id, member.user_id):
                raise HTTPException(404, 'Conversation not found.')


def conversation_service():
    return ConversationService(database_path())
