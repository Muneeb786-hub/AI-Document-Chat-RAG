'use client';

import { ChevronLeft, PanelLeft } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ErrorText } from '@/components/accounts/forms';
import { ChatContainer } from '@/components/chat/ChatContainer';
import { ConversationsDialog } from '@/components/chat/ConversationsDialog';
import { CommandPalette, type Command } from '@/components/common/CommandPalette';
import { Menu } from '@/components/common/Menu';
import { ModalFrame } from '@/components/common/ModalFrame';
import { ComparisonPanel } from '@/components/documents/ComparisonPanel';
import { DocumentsPanel } from '@/components/documents/DocumentsPanel';
import { DocumentViewer } from '@/components/documents/DocumentViewer';
import { WorkspaceGate } from '@/components/layout/WorkspaceGate';
import { WorkspacePicker } from '@/components/layout/WorkspacePicker';
import { SettingsDialog } from '@/components/settings/SettingsDialog';
import { useChatStream } from '@/hooks/useChatStream';
import { useDocuments } from '@/hooks/useDocuments';
import { useServerReachable } from '@/hooks/useServerReachable';
import type { Access } from '@/lib/access';
import type { Role } from '@/lib/api';
import { exportChatAsJSON, exportChatAsMarkdown, exportChatAsPDF } from '@/lib/export';
import { NARROW, useMedia } from '@/lib/media';
import { MAX_COMPARED_DOCUMENTS } from '@/lib/selection';
import { checkFiles } from '@/lib/uploads';
import { Citation, DEFAULT_RAG_SETTINGS, RAGSettings } from '@/types/chat';
import type { DocumentItem } from '@/types/document';

export default function Home() {
  return <WorkspaceGate>{(session, access) => <Workspace demoMode={session.mode === 'demo'} role={session.role} access={access} />}</WorkspaceGate>;
}

function Workspace({ demoMode, role, access }: { demoMode: boolean; role?: Role; access: Access }) {
  // Token modes have no roles. The server enforces roles; this only hides actions that would be refused.
  const canWrite = role !== 'reader';
  const signedIn = role !== undefined;
  const library = useDocuments();
  const { documents, selectedDocIds, selectionNotice, activePreviewDoc, setActivePreviewDoc, uploadingFiles, handleUpload } = library;
  const [settings, setSettings] = useState<RAGSettings>(DEFAULT_RAG_SETTINGS);
  const chat = useChatStream(selectedDocIds, settings, signedIn);
  const { messages, activeCitation, setActiveCitation } = chat;
  const reachable = useServerReachable();

  const narrow = useMedia(NARROW);
  // Between these widths there is room for two columns, so an open source takes the place of the documents.
  const twoColumns = useMedia('(max-width:1279px)');
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [documentsOpen, setDocumentsOpen] = useState(false);
  const [sourceOpen, setSourceOpen] = useState(false);
  const [dialog, setDialog] = useState<'conversations' | 'settings' | 'palette' | null>(null);
  const [comparisonIds, setComparisonIds] = useState<string[] | null>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const sidebarShown = !narrow && sidebarOpen && !(twoColumns && sourceOpen);

  const header = useRef<HTMLElement>(null);
  const sourceTrigger = useRef<HTMLElement | null>(null);
  const openSource = (document: DocumentItem | null, citation: Citation | null) => {
    sourceTrigger.current = window.document.activeElement instanceof HTMLElement ? window.document.activeElement : null;
    setActivePreviewDoc(document); setActiveCitation(citation); setDocumentsOpen(false); setSourceOpen(true);
  };
  const closeSource = () => {
    setSourceOpen(false); setActiveCitation(null);
    // The control may have gone with the screen it was on; the keyboard then continues from the top of the page.
    requestAnimationFrame(() => {
      // The next frame can be late. By then the dialog has returned the focus, or the person has moved on; leave both alone.
      if (document.activeElement && document.activeElement !== document.body) return;
      (sourceTrigger.current?.isConnected ? sourceTrigger.current : header.current?.querySelector('button'))?.focus({ preventScroll: true });
    });
  };
  const toggleDocuments = useCallback(() => {
    if (narrow) setDocumentsOpen(open => !open);
    else if (twoColumns && sourceOpen) { setSourceOpen(false); setActiveCitation(null); setSidebarOpen(true); }
    else setSidebarOpen(open => !open);
  }, [narrow, twoColumns, sourceOpen, setActiveCitation]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!event.metaKey && !event.ctrlKey) return;
      const key = event.key.toLowerCase();
      if (key === 'k') { event.preventDefault(); setDialog(open => open === 'palette' ? null : 'palette'); }
      else if (key === 'b') {
        event.preventDefault();
        // Another dialog in front keeps the page behind it as it is.
        if (!document.querySelector('dialog[open]:not(.documents)')) toggleDocuments();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [toggleDocuments]);

  const addFiles = (files: File[]) => {
    const { accepted, refused: messages } = checkFiles(files);
    setRefused(messages.join('\n') || null);
    if (accepted.length) void handleUpload(accepted);
  };
  const newConversation = () => { chat.clearChat(); setSourceOpen(false); };
  const canCompare = selectedDocIds.length >= 2 && selectedDocIds.length <= MAX_COMPARED_DOCUMENTS;
  const compare = () => { if (canCompare) setComparisonIds([...selectedDocIds]); };
  const onLoadSample = demoMode && canWrite ? library.handleLoadSample : undefined;

  // The welcome text belongs to the page, not to the conversation.
  const exported = messages.filter(message => message.id !== 'welcome');
  const hasMessages = exported.length > 0;
  const print = async () => {
    if (!await exportChatAsPDF(exported)) setRefused('The browser blocked the print window. Allow pop-ups for this site, then try again.');
  };
  const exports = [
    { label: 'Export as Markdown', onSelect: () => exportChatAsMarkdown(exported) },
    { label: 'Export as JSON', onSelect: () => exportChatAsJSON(exported, documents) },
    { label: 'Print or save as PDF', onSelect: () => void print() },
  ];
  const commands: Command[] = [
    { label: 'New conversation', words: 'clear', run: newConversation },
    ...(signedIn ? [{ label: 'Conversations', words: 'saved history', run: () => setDialog('conversations') }] : []),
    ...(canCompare ? [{ label: `Compare ${selectedDocIds.length} documents`, run: compare }] : []),
    ...(hasMessages ? exports.map(({ label, onSelect }) => ({ label, words: 'export report', run: onSelect })) : []),
    ...(onLoadSample ? [{ label: 'Load the sample paper', words: 'demo', run: () => void onLoadSample() }] : []),
    { label: 'Settings', words: 'preferences search theme account members usage', run: () => setDialog('settings') },
  ];

  const problem = [refused, library.error].filter(Boolean).join('\n') || null;
  const dismissProblem = () => { setRefused(null); library.clearError(); };
  const place = <WorkspacePicker access={access} />;
  const panel = <DocumentsPanel library={library} place={place} canWrite={canWrite} problem={problem} onDismissProblem={dismissProblem} onFiles={addFiles} onLoadSample={onLoadSample} onView={document => openSource(document, null)} onCompare={compare} />;
  const viewer = <DocumentViewer
    key={`${activePreviewDoc?.id}:${activePreviewDoc?.status}:${activePreviewDoc?.chunk_count}:${activePreviewDoc?.index_id}:${activeCitation?.id}`}
    document={activePreviewDoc} activeCitation={activeCitation} scoreThreshold={settings.scoreThreshold} demoMode={demoMode} screen={narrow} onClose={closeSource} />;
  const toggle = <button type="button" onClick={toggleDocuments} aria-expanded={sidebarShown} aria-label="Documents sidebar" title="Documents sidebar (⌘B or Ctrl+B)" className="btn sq"><PanelLeft aria-hidden className="icon" /></button>;

  return (
    <div className="app">
      {sidebarShown && <aside aria-label="Documents" className="side"><div className="bar"><h1>AI Document Chat</h1><span className="gap" />{toggle}</div>{panel}</aside>}
      <main className="main">
        <header ref={header} className="bar">
          {!sidebarShown && <h1 className="sr">AI Document Chat</h1>}
          {narrow ? <>
            <button type="button" onClick={() => setDocumentsOpen(true)} className="btn">Documents{' '}{uploadingFiles.length > 0 ? <span className="muted">Adding {uploadingFiles.length}…</span> : selectedDocIds.length > 0 && <span className="muted">{selectedDocIds.length} selected</span>}</button>
            <span className="gap" />
            <button type="button" onClick={newConversation} aria-label="New conversation" className="btn">New</button>
            <Menu header={access.kind === 'accounts' ? <strong>{access.workspace.name}</strong> : access.corpus} items={[
              ...(signedIn ? [{ label: 'Conversations', onSelect: () => setDialog('conversations') }] : []),
              ...(hasMessages ? exports : []),
              { label: 'Settings', onSelect: () => setDialog('settings') },
            ]}>Menu</Menu>
          </> : <>
            {!sidebarShown && <>{toggle}{place}</>}
            <button type="button" onClick={newConversation} className="btn">New conversation</button>
            <span className="gap" />
            {signedIn && <button type="button" onClick={() => setDialog('conversations')} className="btn">Conversations</button>}
            <Menu disabled={!hasMessages} title={hasMessages ? undefined : 'Nothing to export yet'} items={exports}>Export</Menu>
            <button type="button" onClick={() => setDialog('settings')} className="btn">Settings</button>
          </>}
        </header>
        {!reachable && <p role="status" className="strip warn">The server cannot be reached. Trying again every few seconds.</p>}
        {access.kind === 'accounts' && access.error && <p role="alert" className="strip bad">{access.error}</p>}
        {/* The documents list shows these beside the documents instead, when it is open. */}
        {problem && !sidebarShown && !(narrow && documentsOpen) && <div className="strip bad"><div><ErrorText>{problem}</ErrorText></div><button type="button" onClick={() => { header.current?.querySelector('button')?.focus(); dismissProblem(); }} aria-label="Dismiss message" className="btn text">Dismiss</button></div>}
        {selectionNotice && !sidebarShown && !(narrow && documentsOpen) && <p role="status" className="strip warn">{selectionNotice}</p>}
        <ChatContainer
          messages={messages} isStreaming={chat.isStreaming} activeCitation={sourceOpen ? activeCitation : null}
          selectedDocCount={selectedDocIds.length} documentCount={documents.length} listState={library.listState}
          demoMode={demoMode} canWrite={canWrite} narrow={narrow}
          onOpenDocuments={() => setDocumentsOpen(true)} onFiles={addFiles} onSelectAll={library.selectAllDocuments}
          onSendMessage={question => void chat.sendMessage(question)} onAskExactly={question => void chat.sendMessage(question, true)} onStopStreaming={chat.stopStreaming}
          onCitationClick={citation => openSource(documents.find(document => document.id === citation.doc_id) ?? null, citation)} />
      </main>
      {!narrow && sourceOpen && <aside aria-label="Source inspector" className="inspect" onKeyDown={event => { if (event.key === 'Escape') closeSource(); }}>{viewer}</aside>}
      {narrow && sourceOpen && <ModalFrame label="Source inspector" onClose={closeSource} initialFocus="[data-back]" className="sheet">{viewer}</ModalFrame>}
      {narrow && documentsOpen && <ModalFrame label="Documents" onClose={() => setDocumentsOpen(false)} initialFocus="[data-back]" className="sheet documents">
        <div className="bar"><button type="button" data-back onClick={() => setDocumentsOpen(false)} className="btn"><ChevronLeft aria-hidden className="icon" />Conversation</button><h2>Documents</h2></div>
        {panel}
      </ModalFrame>}

      {dialog === 'conversations' && <ConversationsDialog
        onOpen={conversation => { chat.openConversation(conversation); setSourceOpen(false); setDialog(null); }}
        onDeleted={id => { if (chat.isOpen(id)) newConversation(); }}
        onClose={() => setDialog(null)} />}
      {dialog === 'settings' && <SettingsDialog access={access} settings={settings} onApply={setSettings} onClose={() => setDialog(null)} />}
      {dialog === 'palette' && <CommandPalette commands={commands} documents={documents} onSelectDocument={document => openSource(document, null)} onClose={() => setDialog(null)} />}
      {comparisonIds && <ComparisonPanel key={comparisonIds.join(',')} documents={comparisonIds.map(id => documents.find(document => document.id === id)).filter(document => document !== undefined)} scoreThreshold={settings.scoreThreshold} onClose={() => setComparisonIds(null)} />}
    </div>
  );
}
