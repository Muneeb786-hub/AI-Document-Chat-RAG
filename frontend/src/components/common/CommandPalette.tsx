'use client';
import { Search } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { DocumentItem } from '@/types/document';
import { ModalFrame } from './ModalFrame';

export interface Command { label: string; words?: string; run: () => void }

export function CommandPalette({ commands, documents, onSelectDocument, onClose }: {
  commands: Command[]; documents: DocumentItem[]; onSelectDocument: (document: DocumentItem) => void; onClose: () => void;
}) {
  const [query, setQuery] = useState('');
  const [index, setIndex] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const matches = (text: string) => text.toLowerCase().includes(query.trim().toLowerCase());
  const actions = commands.filter(command => matches(`${command.label} ${command.words ?? ''}`));
  const files = documents.map(document => ({ id: document.id, label: document.original_filename || document.filename, run: () => onSelectDocument(document) })).filter(file => matches(file.label));
  const options = [...actions, ...files];
  useEffect(() => { list.current?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' }); }, [index]);
  // Closes first, so that a dialog the command opens gives focus back to the page and not to this list.
  const choose = (option?: { run: () => void }) => { if (option) { onClose(); option.run(); } };
  const option = (item: { label: string; run: () => void }, position: number, key: string) => (
    <div key={key} id={`option-${position}`} role="option" aria-selected={index === position} onMouseMove={() => setIndex(position)} onClick={() => choose(item)} className="name">{item.label}</div>
  );
  return (
    <ModalFrame label="Command palette" onClose={onClose} initialFocus="input" className="d-palette">
      <div className="find big"><Search aria-hidden className="icon" />
        <input type="text" role="combobox" aria-label="Command or document" aria-expanded aria-controls="palette-options" aria-activedescendant={options.length ? `option-${index}` : undefined}
          placeholder="Type a command or a document name" value={query} onChange={event => { setQuery(event.target.value); setIndex(0); }} onKeyDown={event => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault();
              if (options.length) setIndex((index + (event.key === 'ArrowDown' ? 1 : options.length - 1)) % options.length);
            } else if (event.key === 'Enter') { event.preventDefault(); choose(options[index]); }
          }} />
      </div>
      <div ref={list} id="palette-options" role="listbox" aria-label="Commands and documents" className="options">
        {actions.length > 0 && <div role="group" aria-label="Commands"><h2 aria-hidden>Commands</h2>{actions.map((item, position) => option(item, position, item.label))}</div>}
        {files.length > 0 && <div role="group" aria-label="Documents"><h2 aria-hidden>Documents</h2>{files.map((item, position) => option(item, actions.length + position, item.id))}</div>}
      </div>
      {options.length === 0 && <p role="status" className="small muted px-5 pb-5">Nothing matches.</p>}
    </ModalFrame>
  );
}
