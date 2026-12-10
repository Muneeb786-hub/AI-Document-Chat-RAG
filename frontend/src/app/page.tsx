'use client';

import React, { useState, useEffect, useRef } from 'react';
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
import { PanelRightClose, PanelRightOpen } from 'lucide-react';

export default function Home() {
  return <WorkspaceGate>{session => <Workspace demoMode={session.mode === 'demo'} />}</WorkspaceGate>;
}

function Workspace({ demoMode }: { demoMode: boolean }) {
  const {
    documents,
    error,
    selectedDocIds,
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
  } = useChatStream(selectedDocIds, ragSettings);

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
    if (selectedDocIds.length < 2) return;
    const selectedNames = documents
      .filter((d) => selectedDocIds.includes(d.id))
      .map((d) => d.original_filename || d.filename)
      .join(', ');

    sendMessage(
      `Perform a comprehensive comparative analysis between the selected documents (${selectedNames}). Detail key differences, architectural approaches, and quantitative metrics in a side-by-side format.`
    );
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
      />

      {error && <div role="alert" className="px-4 py-3 bg-red-950 text-red-200 text-sm">{error}</div>}
      {/* Main 3-Pane Split Workspace */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Left Sidebar: Document Management with Collapse Support */}
        <Sidebar
          isOpen={isSidebarOpen}
          onToggleOpen={() => setIsSidebarOpen((prev) => !prev)}
          documents={documents}
          selectedDocIds={selectedDocIds}
          activePreviewDoc={activePreviewDoc}
          uploadingFiles={uploadingFiles}
          onUpload={handleUpload}
          onLoadSample={demoMode ? handleLoadSample : undefined}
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
        />

        {/* Center Main: Interactive Chat Feed */}
        <main className="flex-1 flex flex-col min-w-0 h-full relative">
          <ChatContainer
            messages={messages}
            isStreaming={isStreaming}
            activeCitation={activeCitation}
            selectedDocCount={selectedDocIds.length}
            onSendMessage={sendMessage}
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
          <aside className="absolute inset-y-0 right-0 z-30 w-80 max-w-[90vw] md:w-96 lg:static shrink-0 h-full transition-all duration-300">
            <DocumentViewer
              key={`${activePreviewDoc?.id || "empty"}:${activePreviewDoc?.status || "empty"}:${activePreviewDoc?.chunk_count || 0}:${activeCitation?.id || "no-reference"}:${activePreviewDoc?.index_id || "legacy-index"}`}
              demoMode={demoMode}
              document={activePreviewDoc}
              activeCitation={activeCitation}
              onClose={closeInspector}
            />
          </aside>
        )}
      </div>

      {/* Interactive Command Palette (Cmd+K) */}
      {isCommandPaletteOpen && <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
        documents={documents}
        onSelectDocument={(doc) => {
          setActivePreviewDoc(doc);
          setIsInspectorOpen(true);
        }}
        onLoadSample={demoMode ? handleLoadSample : undefined}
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
