'use client';

import React, { useState, useEffect, useRef, useSyncExternalStore } from 'react';
import { Header } from '@/components/layout/Header';
import { Sidebar } from '@/components/layout/Sidebar';
import { ChatContainer } from '@/components/chat/ChatContainer';
import { DocumentViewer } from '@/components/documents/DocumentViewer';
import { CommandPalette } from '@/components/common/CommandPalette';
import { SettingsModal } from '@/components/settings/SettingsModal';
import { WorkspaceGate } from '@/components/layout/WorkspaceGate';
import { useDocuments } from '@/hooks/useDocuments';
import { useChatStream } from '@/hooks/useChatStream';
import { Citation, RAGSettings, DEFAULT_RAG_SETTINGS } from '@/types/chat';
import { exportChatAsMarkdown, exportChatAsJSON } from '@/lib/export';
import { MAX_COMPARED_DOCUMENTS } from '@/lib/selection';
import { ComparisonPanel } from '@/components/documents/ComparisonPanel';
import { ConversationsDialog } from '@/components/chat/ConversationsDialog';
import type { Role } from '@/lib/api';
import { ModalFrame } from '@/components/common/ModalFrame';
import { PanelRightClose, PanelRightOpen } from 'lucide-react';

function subscribeNarrow(callback:()=>void) {
  const query=window.matchMedia('(max-width:1023px)');
  query.addEventListener('change',callback);
  return () => query.removeEventListener('change',callback);
}
function getNarrow() { return window.matchMedia('(max-width:1023px)').matches; }

export default function Home() {
  return <WorkspaceGate>{session => <Workspace demoMode={session.mode === 'demo'} role={session.role} />}</WorkspaceGate>;
}

function Workspace({ demoMode, role }: { demoMode: boolean; role?: Role }) {
  // Token modes have no roles. The server enforces roles; this only hides actions that would be refused.
  const canWrite = role !== 'reader';
  const signedIn = role !== undefined;
  const {
    documents,
    listState,
    error,
    selectedDocIds,
    selectionNotice,
    activePreviewDoc,
    uploadingFiles,
    setActivePreviewDoc,
    toggleDocumentSelection,
    selectAllDocuments,
    clearDocumentSelection,
    handleUpload,
    handleLoadSample,
    handleDelete,
    handleRetry,
  } = useDocuments();

  const narrow = useSyncExternalStore(subscribeNarrow,getNarrow,()=>false);
  const [comparisonIds,setComparisonIds] = useState<string[] | null>(null);
  const [ragSettings, setRagSettings] = useState<RAGSettings>(DEFAULT_RAG_SETTINGS);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const inspectorTrigger = useRef<HTMLElement | null>(null);
  const rememberInspectorTrigger = () => {
    inspectorTrigger.current = window.document.activeElement instanceof HTMLElement ? window.document.activeElement : null;
  };
  const closeInspector = () => {
    setIsInspectorOpen(false);
    requestAnimationFrame(() => {
      if (inspectorTrigger.current?.isConnected) inspectorTrigger.current.focus({ preventScroll: true });
    });
  };
  const [isInspectorOpen, setIsInspectorOpen] = useState(false);
  const [isConversationsOpen, setIsConversationsOpen] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isCommandPaletteOpen, setIsCommandPaletteOpen] = useState(false);

  const {
    messages,
    isStreaming,
    activeCitation,
    setActiveCitation,
    sendMessage,
    stopStreaming,
    clearChat,
    openConversation,
    isOpen,
  } = useChatStream(selectedDocIds, ragSettings, signedIn);

  // Global Keyboard Shortcuts (Cmd+K / Ctrl+K and Cmd+B / Ctrl+B)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey) {
        if (e.key.toLowerCase() === 'k') {
          e.preventDefault();
          setIsCommandPaletteOpen((prev) => !prev);
        } else if (e.key.toLowerCase() === 'b') {
          e.preventDefault();
          setIsSidebarOpen((prev) => !prev);
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // When a citation badge in chat is clicked, set the active citation and open the inspector
  const handleCitationClick = (citation: Citation) => {
    rememberInspectorTrigger();
    setActiveCitation(citation);
    setIsInspectorOpen(true);
    const targetDoc = documents.find((d) => d.id === citation.doc_id);
    if (targetDoc) {
      setActivePreviewDoc(targetDoc);
    }
  };

  // Cross-document comparative query trigger
  const handleCompareSelected = () => {
    if (selectedDocIds.length < 2 || selectedDocIds.length > MAX_COMPARED_DOCUMENTS) return;
    setComparisonIds([...selectedDocIds]);
  };

  return (
    <div className="flex flex-col h-full overflow-hidden bg-[#090d16]">
      {/* Top Navigation Bar */}
      <Header
        documentCount={documents.length}
        selectedCount={selectedDocIds.length}
        messages={messages}
        documents={documents}
        onClearChat={clearChat}
        onOpenCommandPalette={() => setIsCommandPaletteOpen(true)}
        onOpenSettings={() => setIsSettingsOpen(true)}
        signedIn={signedIn}
        onOpenConversations={signedIn ? () => setIsConversationsOpen(true) : undefined}
      />

      {error && <div role="alert" className="px-4 py-3 bg-red-950 text-red-200 text-sm whitespace-pre-line">{error}</div>}
      {/* The open sidebar shows this notice beside the list instead. */}
      {selectionNotice && !isSidebarOpen && <div role="status" className="px-4 py-3 bg-amber-950 text-amber-200 text-sm">{selectionNotice}</div>}
      {/* Main 3-Pane Split Workspace */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Left Sidebar: Document Management with Collapse Support */}
        <Sidebar
          isOpen={isSidebarOpen}
          onToggleOpen={() => setIsSidebarOpen((prev) => !prev)}
          documents={documents}
          listState={listState}
          selectedDocIds={selectedDocIds}
          selectionNotice={selectionNotice}
          activePreviewDoc={activePreviewDoc}
          uploadingFiles={uploadingFiles}
          onUpload={handleUpload}
          onLoadSample={demoMode && canWrite ? handleLoadSample : undefined}
          onToggleSelect={toggleDocumentSelection}
          onSelectAll={selectAllDocuments}
          onClearAll={clearDocumentSelection}
          onSelectPreview={(doc) => {
            rememberInspectorTrigger();
            setActivePreviewDoc(doc);
            setActiveCitation(null);
            setIsInspectorOpen(true);
          }}
          onDelete={handleDelete}
          onRetry={handleRetry}
          onCompareSelected={handleCompareSelected}
          canWrite={canWrite}
        />

        {/* Center Main: Interactive Chat Feed */}
        <main className="flex-1 flex flex-col min-w-0 h-full relative">
          <ChatContainer
            messages={messages}
            isStreaming={isStreaming}
            activeCitation={activeCitation}
            selectedDocCount={selectedDocIds.length}
            documentCount={documents.length}
            listState={listState}
            demoMode={demoMode}
            canWrite={canWrite}
            onOpenDocuments={() => setIsSidebarOpen(true)}
            onSelectAll={selectAllDocuments}
            onSendMessage={sendMessage}
            onAskExactly={question => void sendMessage(question, true)}
            onStopStreaming={stopStreaming}
            onCitationClick={handleCitationClick}
          />

          {/* Toggle Inspector Floating Button */}
          <button
            onClick={() => setIsInspectorOpen((prev) => !prev)}
            className="absolute top-4 right-4 z-20 p-2 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-white transition-all shadow-lg backdrop-blur-sm"
            title={isInspectorOpen ? 'Collapse Document Inspector' : 'Expand Document Inspector'}
          >
            {isInspectorOpen ? (
              <PanelRightClose className="w-4 h-4" />
            ) : (
              <PanelRightOpen className="w-4 h-4 text-cyan-400" />
            )}
          </button>
        </main>

        {/* Right Drawer: Document & Grounding Inspector */}
        {isInspectorOpen && (
          narrow ? <ModalFrame label="Source inspector" onClose={closeInspector} initialFocus="[role=tab][aria-selected=true]" className="fixed inset-y-0 left-auto right-0 m-0 p-0 w-[min(100vw,24rem)] h-dvh max-h-dvh max-w-full rounded-none">
            <DocumentViewer key={`${activePreviewDoc?.id}:${activeCitation?.id}`} demoMode={demoMode} document={activePreviewDoc} activeCitation={activeCitation} scoreThreshold={ragSettings.scoreThreshold} onClose={closeInspector} />
          </ModalFrame> : <aside aria-label="Source inspector" className="w-96 shrink-0 h-full">
            <DocumentViewer
              key={`${activePreviewDoc?.id || "empty"}:${activePreviewDoc?.status || "empty"}:${activePreviewDoc?.chunk_count || 0}:${activeCitation?.id || "no-reference"}:${activePreviewDoc?.index_id || "legacy-index"}`}
              demoMode={demoMode}
              document={activePreviewDoc}
              activeCitation={activeCitation}
              scoreThreshold={ragSettings.scoreThreshold}
              onClose={closeInspector}
            />
          </aside>
        )}
      </div>

      {isConversationsOpen && <ConversationsDialog
        onOpen={conversation => { openConversation(conversation); setIsConversationsOpen(false); }}
        onDeleted={id => { if (isOpen(id)) clearChat(); }}
        onClose={() => setIsConversationsOpen(false)}
      />}

      {comparisonIds && <ComparisonPanel key={comparisonIds.join(',')} documents={comparisonIds.map(id=>documents.find(document=>document.id===id)).filter((document):document is NonNullable<typeof document>=>Boolean(document))} scoreThreshold={ragSettings.scoreThreshold} onClose={()=>setComparisonIds(null)} />}

      {/* Interactive Command Palette (Cmd+K) */}
      {isCommandPaletteOpen && <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
        documents={documents}
        onSelectDocument={(doc) => {
          setActivePreviewDoc(doc);
          setIsInspectorOpen(true);
        }}
        onLoadSample={demoMode && canWrite ? handleLoadSample : undefined}
        onCompareSelected={handleCompareSelected}
        onOpenSettings={() => setIsSettingsOpen(true)}
        onClearChat={clearChat}
        onExportMarkdown={() => exportChatAsMarkdown(messages, documents)}
        onExportJson={() => exportChatAsJSON(messages, documents)}
      />}

      {/* RAG Engine Parameters Tuning Modal */}
      {isSettingsOpen && <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        settings={ragSettings}
        onSaveSettings={(newSettings) => setRagSettings(newSettings)}
      />}
    </div>
  );
}
