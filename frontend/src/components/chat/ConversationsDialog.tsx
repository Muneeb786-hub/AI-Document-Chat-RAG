'use client';
import { useEffect, useState } from 'react';
import { buttonClass, ErrorText, Field, quietButtonClass, useAction } from '@/components/accounts/forms';
import { ModalFrame } from '@/components/common/ModalFrame';
import {
  ConversationSummary, deleteConversation, fetchConversation, fetchConversations, renameConversation, SavedConversation,
} from '@/lib/conversations';

export function ConversationsDialog({ onOpen, onDeleted, onClose }: {
  onOpen: (conversation: SavedConversation) => void; onDeleted: (id: string) => void; onClose: () => void;
}) {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const { busy, error, setError, run } = useAction();
  useEffect(() => {
    fetchConversations().then(setItems, err => setError(err instanceof Error ? err.message : 'Conversations could not be loaded.'));
  }, [setError]);

  return (
    <ModalFrame label="Your conversations" onClose={onClose} className="w-[40rem] p-6">
      <div className="space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold">Your conversations</h2>
            <p className="text-sm text-slate-400">Only you can read these. Workspace admins cannot.</p>
          </div>
          <button onClick={onClose} className={quietButtonClass}>Close</button>
        </div>
        <ErrorText>{error}</ErrorText>
        {!items && !error && <p role="status" className="text-sm text-slate-400">Loading conversations…</p>}
        {items?.length === 0 && <p className="text-sm text-slate-400">No saved conversations yet. Your next answer starts one.</p>}
        <ul className="divide-y divide-slate-800">
          {items?.map(item => (
            <li key={item.id} className="py-3">
              {editing?.id === item.id ? (
                <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
                  event.preventDefault();
                  void run(async () => {
                    const { title } = await renameConversation(item.id, editing.title);
                    setItems(items.map(other => other.id === item.id ? { ...other, title } : other)); setEditing(null);
                  });
                }}>
                  <div className="min-w-0 flex-1 basis-56"><Field label="Title" required autoFocus maxLength={80} value={editing.title} onChange={event => setEditing({ id: item.id, title: event.target.value })} /></div>
                  <button disabled={busy} className={buttonClass}>Save</button>
                  <button type="button" onClick={() => setEditing(null)} className={quietButtonClass}>Cancel</button>
                </form>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-0 flex-1 basis-56">
                    <button disabled={busy} onClick={() => void run(async () => onOpen(await fetchConversation(item.id)))} className="max-w-full break-words text-left text-sm text-indigo-300 hover:underline">{item.title}</button>
                    <p className="text-xs text-slate-400">{new Date(item.updated_at * 1000).toLocaleString()}</p>
                  </div>
                  {deleting === item.id ? <>
                    <button disabled={busy} className="rounded-lg bg-red-700 px-3 py-2 text-sm hover:bg-red-600 disabled:opacity-50" onClick={() => void run(async () => {
                      await deleteConversation(item.id);
                      setItems(items.filter(other => other.id !== item.id)); setDeleting(null); onDeleted(item.id);
                    })}>Yes, delete</button>
                    <button onClick={() => setDeleting(null)} className={quietButtonClass}>Keep</button>
                  </> : <>
                    <button aria-label={`Rename ${item.title}`} onClick={() => setEditing({ id: item.id, title: item.title })} className={quietButtonClass}>Rename</button>
                    <button aria-label={`Delete ${item.title}`} onClick={() => setDeleting(item.id)} className={quietButtonClass}>Delete</button>
                  </>}
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </ModalFrame>
  );
}
