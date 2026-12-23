"""Saved conversations. Answers are verbatim quotes, so each saved answer is another copy of document text."""


def erase_quotes(db, doc_id):
    """Remove every saved answer that quotes a document. Runs in the transaction that starts its deletion."""
    quoting = 'SELECT turn_id FROM turn_documents WHERE doc_id=?'
    db.execute(f"UPDATE conversation_turns SET answer=NULL,sources='[]' WHERE id IN ({quoting})", (doc_id,))
    db.execute(f'DELETE FROM turn_documents WHERE turn_id IN ({quoting})', (doc_id,))


def erase_member_conversations(db, workspace_id, user_id):
    """Nobody else may read these, so they go when the person loses the workspace. Votes on them go too."""
    db.execute("""DELETE FROM feedback WHERE workspace_id=? AND user_id=? AND message_id IN
        (SELECT t.id FROM conversation_turns t JOIN conversations c ON c.id=t.conversation_id WHERE c.workspace_id=? AND c.user_id=?)""",
        (workspace_id, user_id, workspace_id, user_id))
    db.execute("""DELETE FROM feedback_sources WHERE workspace_id=? AND user_id=? AND message_id IN
        (SELECT t.id FROM conversation_turns t JOIN conversations c ON c.id=t.conversation_id WHERE c.workspace_id=? AND c.user_id=?)""",
        (workspace_id, user_id, workspace_id, user_id))
    db.execute('DELETE FROM conversations WHERE workspace_id=? AND user_id=?', (workspace_id, user_id))  # Turns cascade.
