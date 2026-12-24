'use client';
import { Ellipsis } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ErrorText, Field, useAction } from '@/components/accounts/forms';
import { Menu } from '@/components/common/Menu';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import {
  ConversationSummary, deleteConversation, fetchConversation, fetchConversations, renameConversation, SavedConversation,
} from '@/lib/conversations';

export function ConversationsDialog({ onOpen, onDeleted, onClose }: {
  onOpen: (conversation: SavedConversation) => void; onDeleted: (id: string) => void; onClose: () => void;
}) {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const { busy, error, setError, run } = useAction();
  useEffect(() => {
    fetchConversations().then(setItems, err => setError(err instanceof Error ? err.message : 'Conversations could not be loaded.'));
  }, [setError]);

  /** The buttons of a finished rename or deletion disappear, so focus goes back to the row, or to the list without it. */
  const finish = (id: string, change: () => void) => {
    flushSync(() => { change(); setEditing(null); setDeleting(null); });
    (list.current?.querySelector<HTMLElement>(`[data-row="${id}"] [aria-haspopup]`) ?? list.current)?.focus();
  };

  return (
    <ModalFrame label="Conversations" onClose={onClose} className="d-conv">
      <DialogHead title="Conversations" closeLabel="Close conversations" onClose={onClose}>Only you can read these. Workspace admins cannot.</DialogHead>
      <div className="dlg-body">
        <ErrorText>{error}</ErrorText>
        {!items && !error && <p role="status" className="small muted">Loading conversations…</p>}
        {items?.length === 0 && <p className="small muted">No saved conversations yet. Your next answer starts one.</p>}
        <ul ref={list} tabIndex={-1} aria-label="Saved conversations" className="rows">
          {items?.map(item => (
            <li key={item.id} data-row={item.id}>
              {editing?.id === item.id ? (
                <form className="form inline" onSubmit={event => {
                  event.preventDefault();
                  void run(async () => {
                    const { title } = await renameConversation(item.id, editing.title);
                    finish(item.id, () => setItems(items.map(other => other.id === item.id ? { ...other, title } : other)));
                  });
                }}>
                  <Field label="Title" required autoFocus maxLength={80} value={editing.title} onChange={event => setEditing({ id: item.id, title: event.target.value })} />
                  <button disabled={busy} className="btn primary">Save</button>
                  <button type="button" onClick={() => finish(item.id, () => {})} className="btn">Cancel</button>
                </form>
              ) : <>
                <div>
                  <button type="button" disabled={busy} onClick={() => void run(async () => onOpen(await fetchConversation(item.id)))} className="btn text title">{item.title}</button>
                  <p className="tiny muted">{new Date(item.updated_at * 1000).toLocaleString()}</p>
                </div>
                {deleting === item.id ? <>
                  <button type="button" autoFocus onClick={() => finish(item.id, () => {})} className="btn line">Keep</button>
                  <button type="button" disabled={busy} className="btn danger" onClick={() => void run(async () => {
                    await deleteConversation(item.id);
                    onDeleted(item.id);
                    finish(item.id, () => setItems(items.filter(other => other.id !== item.id)));
                  })}>Yes, delete</button>
                </> : (
                  <Menu label={`Actions for ${item.title}`} className="btn sq" items={[
                    { label: 'Rename', onSelect: () => setEditing({ id: item.id, title: item.title }) },
                    { label: 'Delete', danger: true, onSelect: () => setDeleting(item.id) },
                  ]}><Ellipsis aria-hidden className="icon" /></Menu>
                )}
              </>}
            </li>
          ))}
        </ul>
      </div>
    </ModalFrame>
  );
}
