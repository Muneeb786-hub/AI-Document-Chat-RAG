'use client';

import { Mic, MicOff } from 'lucide-react';
import { useState, useRef, useEffect, useSyncExternalStore, type FormEvent, type KeyboardEvent } from 'react';
import { Menu } from '@/components/common/Menu';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import { withDictation } from '@/lib/dictation';

interface ChatInputProps {
  onSendMessage: (text: string) => void;
  onStopStreaming: () => void;
  isStreaming: boolean;
  selectedDocCount: number;
  demoMode: boolean;
  narrow: boolean;
}

const PROMPT_SUGGESTIONS = [
  'Summarize the core findings and key takeaways',
  'Extract verified facts, dates, and quantitative metrics',
  'What are the primary conclusions stated in the document?',
];

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type SpeechWindow = Window & {
  SpeechRecognition?: new () => SpeechRecognitionInstance;
  webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
};

const speechRecognition = () => (window as SpeechWindow).SpeechRecognition || (window as SpeechWindow).webkitSpeechRecognition;
const neverChanges = () => () => {};

export function ChatInput({ onSendMessage, onStopStreaming, isStreaming, selectedDocCount, demoMode, narrow }: ChatInputProps) {
  const [input, setInput] = useState('');
  const [isListening, setIsListening] = useState(false);
  const [explaining, setExplaining] = useState(false);
  const canDictate = useSyncExternalStore(neverChanges, () => Boolean(speechRecognition()), () => false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const beforeDictation = useRef('');

  // The style sheet limits the height, so a long question scrolls instead of covering the conversation.
  useEffect(() => {
    if (!textareaRef.current) return;
    textareaRef.current.style.height = 'auto';
    textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`;
  }, [input]);

  // Initialize Web Speech API
  useEffect(() => {
    const SpeechRecognition = speechRecognition();
    if (SpeechRecognition) {
      const recognition = new SpeechRecognition();
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.lang = 'en-US';

      recognition.onresult = (event) => {
        setInput(withDictation(beforeDictation.current, event.results));
      };

      recognition.onerror = () => {
        setIsListening(false);
      };

      recognition.onend = () => {
        setIsListening(false);
      };

      recognitionRef.current = recognition;
      return () => { recognition.onend = null; recognition.onerror = null; recognition.onresult = null; recognition.abort(); };
    }
  }, []);

  const toggleVoiceInput = () => {
    if (!recognitionRef.current) return;
    if (isListening) {
      recognitionRef.current.stop();
      setIsListening(false);
    } else {
      try {
        beforeDictation.current = input;
        recognitionRef.current.start();
        setIsListening(true);
      } catch {
        setIsListening(false);
      }
    }
  };

  /** Drops words still being recognised, so a late result cannot replace what the person typed or sent. */
  const endDictation = () => {
    recognitionRef.current?.abort();
    setIsListening(false);
  };

  const handleSubmit = (e?: FormEvent) => {
    if (e) e.preventDefault();
    if (!input.trim() || isStreaming) return;
    endDictation();
    onSendMessage(input.trim());
    setInput('');
  };

  const handleSuggestionClick = (promptText: string) => {
    if (selectedDocCount === 0 || isStreaming) return;
    endDictation();
    setInput(promptText);
    textareaRef.current?.focus();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const ready = selectedDocCount > 0;
  const documents = `${selectedDocCount} ${narrow ? '' : 'selected '}document${selectedDocCount === 1 ? '' : 's'}`;
  return (
    <div className="compose">
      <form onSubmit={handleSubmit} className="box-ask">
        <textarea ref={textareaRef} aria-label="Your question" value={input} rows={1} disabled={!ready} onKeyDown={handleKeyDown}
          onChange={event => { endDictation(); setInput(event.target.value); }} placeholder={ready ? `Ask about ${documents}` : 'Select a document first'} />
        {canDictate && !isStreaming && <button type="button" disabled={!ready} onClick={toggleVoiceInput} aria-label={isListening ? 'Stop dictation' : 'Voice dictation'} title={isListening ? 'Listening. Choose to stop.' : 'Voice dictation'} className={`btn sq ${isListening ? 'bad' : ''}`}>
          {isListening ? <MicOff aria-hidden className="icon" /> : <Mic aria-hidden className="icon" />}
        </button>}
        {isStreaming ? <button type="button" onClick={onStopStreaming} className="btn line">Stop</button>
          : <button disabled={!ready || !input.trim()} className="btn primary">Ask</button>}
      </form>
      <div className="mode">
        <span>{demoMode ? 'Offline demo. Quotes only, no AI calls.' : 'Live answers. Check important ones in their source.'}</span>
        <button type="button" aria-label={demoMode ? 'About the offline demo' : 'About live answers'} onClick={() => setExplaining(true)} className="btn text">About</button>
        {!demoMode && ready && !input && !isStreaming && <Menu className="btn text" items={PROMPT_SUGGESTIONS.map(label => ({ label, onSelect: () => handleSuggestionClick(label) }))}>Suggestions</Menu>}
      </div>
      {explaining && <ModalFrame label={demoMode ? 'Offline demo' : 'Live answers'} onClose={() => setExplaining(false)} className="d-info">
        <DialogHead title={demoMode ? 'Offline demo' : 'Live answers'} closeLabel="Close explanation" onClose={() => setExplaining(false)} />
        <div className="dlg-body small">{demoMode ? <>
          <p>The demo finds the closest passages in your documents by matching words, and quotes them. It does not write answers and makes no AI calls.</p>
          <p className="mt-3">It cannot tell whether a passage answers the question. At a minimum match of 0 it quotes the closest passages even when they are unrelated. Raise the minimum match in Settings, under Preferences, to leave weak matches out.</p>
          <p className="mt-3">Its documents are stored apart from any live data. Plans and payments are simulated.</p>
        </> : <>
          <p>Questions and matching passages are sent to the AI provider this server uses. Quotations are checked against your documents before you see them.</p>
          <p className="mt-3">An answer can still leave something out. Open its sources before you rely on it.</p>
        </>}</div>
      </ModalFrame>}
    </div>
  );
}
