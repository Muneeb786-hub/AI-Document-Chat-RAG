"""Durable, private, client-reported votes. Never store question/answer text or credentials."""
import time
from fastapi import HTTPException
from app.core.identity import owner_context


class FeedbackService:
    def __init__(self, repository):
        self.repository=repository

    @staticmethod
    def owner():
        owner=owner_context.get()
        if not isinstance(owner,str) or not owner:
            raise HTTPException(403,'An authenticated corpus owner is required.')
        return owner

    def save(self,message_id,answer_sha256,rating,document_ids):
        owner=self.owner()
        ids=sorted(set(document_ids))
        with self.repository.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            self._prune(db)
            for doc_id in ids:
                row=db.execute("SELECT 1 FROM documents WHERE id=? AND owner_id=? AND status='ready'",(doc_id,owner)).fetchone()
                if row is None:
                    raise HTTPException(404,'Document not found or unavailable.')
            previous=db.execute('SELECT answer_sha256 FROM feedback WHERE owner_id=? AND message_id=?',(owner,message_id)).fetchone()
            if previous:
                original={r[0] for r in db.execute('SELECT doc_id FROM feedback_sources WHERE owner_id=? AND message_id=?',(owner,message_id))}
                if previous[0] != answer_sha256 or original != set(ids):
                    raise HTTPException(409,'Feedback is bound to a different response.')
            elif db.execute('SELECT COUNT(*) FROM feedback WHERE owner_id=?',(owner,)).fetchone()[0] >= 1000:
                raise HTTPException(409,'Feedback storage limit reached. Remove earlier votes before adding more.')
            db.execute('INSERT INTO feedback VALUES (?,?,?,?,?) ON CONFLICT(owner_id,message_id) DO UPDATE SET rating=excluded.rating,updated_at=excluded.updated_at',
                       (owner,message_id,answer_sha256,rating,time.time()))
            for doc_id in ids:
                db.execute('INSERT OR IGNORE INTO feedback_sources VALUES (?,?,?)',(owner,message_id,doc_id))
        return self.get(message_id)

    @staticmethod
    def _prune(db):
        cutoff=time.time()-90*86400
        db.execute('DELETE FROM feedback_sources WHERE (owner_id,message_id) IN (SELECT owner_id,message_id FROM feedback WHERE updated_at<?)',(cutoff,))
        db.execute('DELETE FROM feedback WHERE updated_at<?',(cutoff,))

    def get(self,message_id):
        owner=self.owner()
        with self.repository.connection() as db:
            self._prune(db)
            row=db.execute('SELECT message_id,answer_sha256,rating,updated_at FROM feedback WHERE owner_id=? AND message_id=?',(owner,message_id)).fetchone()
            ids=[r[0] for r in db.execute('SELECT doc_id FROM feedback_sources WHERE owner_id=? AND message_id=? ORDER BY doc_id',(owner,message_id))]
        if row is None:
            raise HTTPException(404,'Feedback not found.')
        return dict(row) | {'document_ids':ids,'verification':'client_reported'}

    def delete(self,message_id):
        owner=self.owner()
        with self.repository.connection() as db:
            db.execute('DELETE FROM feedback WHERE owner_id=? AND message_id=?',(owner,message_id))
            db.execute('DELETE FROM feedback_sources WHERE owner_id=? AND message_id=?',(owner,message_id))
