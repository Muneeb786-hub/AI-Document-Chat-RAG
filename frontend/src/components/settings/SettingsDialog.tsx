'use client';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import { ErrorText } from '@/components/accounts/forms';
import type { Access } from '@/lib/access';
import { PHONE, useMedia } from '@/lib/media';
import type { RAGSettings } from '@/types/chat';
import { MembersSection } from './MembersSection';
import { PreferencesSection } from './PreferencesSection';
import { ProfileSection } from './ProfileSection';
import { UsageSection } from './UsageSection';
import { WorkspaceSection } from './WorkspaceSection';

const NAMES = { profile: 'Profile', workspace: 'Workspace', members: 'Members', usage: 'Usage & Plans', preferences: 'Preferences' };
type View = keyof typeof NAMES;

/** Hides sections that do not apply. The server checks every action again. */
function viewsFor(access: Access): View[] {
  if (access.kind === 'token') return ['preferences'];
  return access.workspace.role === 'admin' ? ['profile', 'workspace', 'members', 'usage', 'preferences'] : ['profile', 'workspace', 'usage', 'preferences'];
}

export function SettingsDialog({ access, settings, onApply, onClose }: {
  access: Access; settings: RAGSettings; onApply: (settings: RAGSettings) => void; onClose: () => void;
}) {
  const phone = useMedia(PHONE);
  const views = viewsFor(access);
  const [chosen, setChosen] = useState<View | null>(null);
  // Kept here, so looking at another section does not lose values that were not applied yet.
  const [draft, setDraft] = useState(settings);
  const box = useRef<HTMLDivElement>(null);
  const view = chosen && views.includes(chosen) ? chosen : phone ? null : views[0];

  // On a phone the list and the section replace each other, so focus has to follow.
  const show = (next: View | null) => {
    const from = view;
    flushSync(() => setChosen(next));
    if (phone) box.current?.querySelector<HTMLElement>(next ? '[data-back]' : `[data-view=${from}]`)?.focus();
  };

  const nav = (
    <nav aria-label="Settings">
      {!phone && <h2>Settings</h2>}
      {views.map(name => (
        <button key={name} type="button" data-view={name} aria-current={name === view ? 'page' : undefined} onClick={() => show(name)} className="btn">
          {NAMES[name]}{phone && <ChevronRight aria-hidden className="icon" />}
        </button>
      ))}
      {access.kind === 'accounts' && <ErrorText>{access.error}</ErrorText>}
      <button type="button" disabled={access.kind === 'accounts' && access.busy} onClick={access.leave} className="btn end">{access.kind === 'accounts' ? 'Sign out' : 'Disconnect'}</button>
    </nav>
  );
  const close = <button type="button" onClick={onClose} aria-label="Close settings" className="btn x">Close</button>;

  return (
    <ModalFrame label="Settings" onClose={onClose} initialFocus="[data-view]" className="d-settings">
      <div ref={box} className="set">
        {phone && !view ? <div className="view"><div className="bar"><span /><h2>Settings</h2>{close}</div>{nav}</div> : <>
          {!phone && nav}
          {view && <div className="view">
            {phone
              ? <div className="bar"><button type="button" data-back onClick={() => show(null)} className="btn"><ChevronLeft aria-hidden className="icon" />Settings</button><h2>{NAMES[view]}</h2>{close}</div>
              : <DialogHead title={NAMES[view]} closeLabel="Close settings" onClose={onClose} />}
            <div key={view} className="dlg-body" tabIndex={0} role="region" aria-label={NAMES[view]}>
              {access.kind === 'accounts' && <>
                {view === 'profile' && <ProfileSection account={access.account} />}
                {view === 'workspace' && <WorkspaceSection access={access} />}
                {view === 'members' && <MembersSection account={access.account} onChanged={access.reload} />}
                {view === 'usage' && <UsageSection workspaceName={access.workspace.name} isAdmin={access.workspace.role === 'admin'} />}
              </>}
              {view === 'preferences' && <PreferencesSection applied={settings} draft={draft} onDraft={setDraft} onApply={() => { onApply(draft); onClose(); }} />}
            </div>
          </div>}
        </>}
      </div>
    </ModalFrame>
  );
}
