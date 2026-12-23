"""Durable, private, client-reported votes. Never store question/answer text or credentials."""
import time
from fastapi import HTTPException
from app.core.identity import Member, owner_context


class FeedbackService:
    def __init__(self, repository):
        self.repository=repository
        # Votes belong to one person, inside one workspace when accounts are on.
        self.columns=('workspace_id','user_id') if repository.accounts else ('owner_id',)
        self.where=' AND '.join(f'{column}=?' for column in self.columns)
        self.key=','.join((*self.columns,'message_id'))

    def owner(self):
        """The values of the ownership columns for the current person."""
        owner=owner_context.get()
        if self.repository.accounts and isinstance(owner,Member):
            return (owner.workspace_id,owner.user_id)
        if self.repository.accounts or not isinstance(owner,str) or not owner:
            raise HTTPException(403,'An authenticated corpus owner is required.')
        return (owner,)

    def save(self,message_id,answer_sha256,rating,document_ids):
        owner=self.owner()
        ids=sorted(set(document_ids))
        mine=f'{self.where} AND message_id=?'
        with self.repository.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            self._prune(db)
            for doc_id in ids:
                row=db.execute(f"SELECT 1 FROM documents WHERE id=? AND {self.columns[0]}=? AND status='ready'",(doc_id,owner[0])).fetchone()
                if row is None:
                    raise HTTPException(404,'Document not found or unavailable.')
            previous=db.execute(f'SELECT answer_sha256 FROM feedback WHERE {mine}',(*owner,message_id)).fetchone()
            if previous:
                original={r[0] for r in db.execute(f'SELECT doc_id FROM feedback_sources WHERE {mine}',(*owner,message_id))}
                if previous[0] != answer_sha256 or original != set(ids):
                    raise HTTPException(409,'Feedback is bound to a different response.')
            elif db.execute(f'SELECT COUNT(*) FROM feedback WHERE {self.where}',owner).fetchone()[0] >= 1000:
                raise HTTPException(409,'Feedback storage limit reached. Remove earlier votes before adding more.')
            marks=','.join('?'*len(owner))
            db.execute(f'INSERT INTO feedback VALUES ({marks},?,?,?,?) ON CONFLICT({self.key}) DO UPDATE SET rating=excluded.rating,updated_at=excluded.updated_at',
                       (*owner,message_id,answer_sha256,rating,time.time()))
            for doc_id in ids:
                db.execute(f'INSERT OR IGNORE INTO feedback_sources VALUES ({marks},?,?)',(*owner,message_id,doc_id))
        return self.get(message_id)

    def _prune(self,db):
        cutoff=time.time()-90*86400
        db.execute(f'DELETE FROM feedback_sources WHERE ({self.key}) IN (SELECT {self.key} FROM feedback WHERE updated_at<?)',(cutoff,))
        db.execute('DELETE FROM feedback WHERE updated_at<?',(cutoff,))

    def get(self,message_id):
        owner=self.owner()
        mine=f'{self.where} AND message_id=?'
        with self.repository.connection() as db:
            self._prune(db)
            row=db.execute(f'SELECT message_id,answer_sha256,rating,updated_at FROM feedback WHERE {mine}',(*owner,message_id)).fetchone()
            ids=[r[0] for r in db.execute(f'SELECT doc_id FROM feedback_sources WHERE {mine} ORDER BY doc_id',(*owner,message_id))]
        if row is None:
            raise HTTPException(404,'Feedback not found.')
        return dict(row) | {'document_ids':ids,'verification':'client_reported'}

    def delete(self,message_id):
        owner=self.owner()
        mine=f'{self.where} AND message_id=?'
        with self.repository.connection() as db:
            db.execute(f'DELETE FROM feedback WHERE {mine}',(*owner,message_id))
            db.execute(f'DELETE FROM feedback_sources WHERE {mine}',(*owner,message_id))
