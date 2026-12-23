'use client';

import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import {
  Bot,
  User,
  Copy,
  Check,
  BookOpen,
  Zap,
  Clock,
  ThumbsUp,
  ThumbsDown,
  Search,
} from 'lucide-react';
import { ChatMessage as ChatMessageType, Citation } from '@/types/chat';
import { CitationPill } from './CitationPill';
import { saveFeedback } from '@/lib/api';
import { formatTimeAgo } from '@/lib/utils';

interface ChatMessageProps {
  message: ChatMessageType;
  onCitationClick: (citation: Citation) => void;
  activeCitation: Citation | null;
  onAskExactly?: (question: string) => void;
}

export function ChatMessage({ message, onCitationClick, activeCitation, onAskExactly }: ChatMessageProps) {
  const [copied, setCopied] = useState(false);
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(message.rating ?? null);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [feedbackSaved, setFeedbackSaved] = useState(false);
  const canVote = Boolean(message.feedbackDocumentIds?.length && !message.error && !message.isStreaming);
  const isAssistant = message.role === 'assistant';

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleFeedback = async (type: 'up' | 'down') => {
    if (!canVote || savingFeedback) return;
    const next = feedback === type ? null : type;
    setSavingFeedback(true); setFeedbackError(null); setFeedbackSaved(false);
    try {
      await saveFeedback(message.id, next, message.content, message.feedbackDocumentIds!);
      setFeedback(next); setFeedbackSaved(true);
    } catch (error) { setFeedbackError(error instanceof Error ? error.message : 'Unable to save feedback.'); }
    finally { setSavingFeedback(false); }
  };

  return (
    <div
      role={message.error ? "alert" : undefined}
      className={`group relative flex items-start space-x-3.5 py-4 px-4 rounded-2xl transition-all duration-200 ${
        isAssistant
          ? 'bg-slate-900/40 border border-slate-800/60 hover:border-slate-700/80 shadow-sm'
          : 'bg-indigo-950/20 border border-indigo-900/30'
      }`}
    >
      {/* Avatar */}
      <div
        className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 border ${
          isAssistant
            ? 'bg-gradient-to-tr from-indigo-600 via-indigo-500 to-cyan-400 text-white border-indigo-400/40 shadow-sm shadow-indigo-500/20'
            : 'bg-slate-800 text-slate-300 border-slate-700'
        }`}
      >
        {isAssistant ? <Bot className="w-4 h-4" /> : <User className="w-4 h-4" />}
      </div>

      {/* Content Body */}
      <div className="flex-1 min-w-0 space-y-2">
        {/* Author Header & Floating Actions */}
        <div className="flex flex-wrap gap-2 items-center justify-between">
          <div className="flex items-center space-x-2">
            <span className="text-xs font-bold text-white tracking-wide">
              {isAssistant ? 'Document Assistant' : 'You'}
            </span>
            <span className="text-[10px] text-slate-500 font-mono">
              {formatTimeAgo(message.timestamp)}
            </span>
          </div>

          {/* Action Toolbar on Message Hover */}
          {isAssistant && message.content && (
            <div className="opacity-100 lg:opacity-0 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100 transition-opacity flex items-center space-x-1 bg-slate-900/90 border border-slate-800 rounded-lg p-0.5 shadow-md backdrop-blur-sm">
              <button
                onClick={handleCopy}
                className="min-h-8 min-w-8 grid place-items-center p-1 rounded-md text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
                title="Copy markdown text"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              </button>

              {message.citations && message.citations.length > 0 && (
                <button
                  onClick={() => onCitationClick(message.citations![0])}
                  className="min-h-8 min-w-8 grid place-items-center p-1 rounded-md text-slate-400 hover:text-cyan-400 hover:bg-slate-800 transition-colors"
                  title="Inspect First Citation"
                >
                  <Search className="w-3.5 h-3.5" />
                </button>
              )}

              {canVote && <><button
                disabled={savingFeedback} aria-pressed={feedback === 'up'} aria-label="Mark response helpful"
                onClick={() => handleFeedback('up')}
                className={`min-h-8 min-w-8 grid place-items-center p-1 rounded-md transition-colors ${
                  feedback === 'up'
                    ? 'text-emerald-400 bg-emerald-950/40'
                    : 'text-slate-400 hover:text-emerald-400 hover:bg-slate-800'
                }`}
                title="Save helpful vote (user-reported)"
              >
                <ThumbsUp className="w-3.5 h-3.5" />
              </button>

              <button
                disabled={savingFeedback} aria-pressed={feedback === 'down'} aria-label="Mark response needs review"
                onClick={() => handleFeedback('down')}
                className={`min-h-8 min-w-8 grid place-items-center p-1 rounded-md transition-colors ${
                  feedback === 'down'
                    ? 'text-red-400 bg-red-950/40'
                    : 'text-slate-400 hover:text-red-400 hover:bg-slate-800'
                }`}
                title="Needs Review"
              >
                <ThumbsDown className="w-3.5 h-3.5" />
              </button></>}
            </div>
          )}
        </div>

        {feedbackError && <p role="alert" className="text-xs text-red-300">{feedbackError}</p>}
        {savingFeedback && <p role="status" className="text-xs text-slate-400">Saving feedback…</p>}
        {feedbackSaved && <p role="status" className="text-xs text-slate-400">{feedback ? 'Feedback saved privately. This is a user rating, not verified answer accuracy.' : 'Feedback removed.'}</p>}

        {message.searchedFor && (
          <p className="text-xs text-slate-400 break-words">
            Searched for: <span className="text-slate-200">{message.searchedFor}</span>{' '}
            {onAskExactly && message.typedQuestion && <button onClick={() => onAskExactly(message.typedQuestion!)} className="text-indigo-300 underline">Ask my exact words instead</button>}
          </p>
        )}
        {message.followUpFailed && <p className="text-xs text-amber-200">Your earlier questions could not be used, so this searched for your exact words.</p>}

        {/* Message Markdown Body OR Skeleton Shimmer during stream initiation */}
        {message.isStreaming && !message.content ? (
          <div className="space-y-2 py-1">
            <div className="h-3 w-5/6 rounded skeleton-shimmer" />
            <div className="h-3 w-4/6 rounded skeleton-shimmer" />
            <div className="h-3 w-3/6 rounded skeleton-shimmer" />
          </div>
        ) : (
          <div className="text-xs text-slate-200 leading-relaxed prose prose-invert max-w-none prose-p:my-1.5 prose-headings:my-2 prose-ul:my-1.5 prose-li:my-0.5 prose-pre:bg-slate-950 prose-pre:border prose-pre:border-slate-800 prose-code:text-cyan-300">
            <ReactMarkdown skipHtml disallowedElements={['img']}>{message.content}</ReactMarkdown>

            {message.isStreaming && (
              <span className="inline-block w-2 h-4 ml-1 bg-cyan-400 animate-pulse align-middle rounded-sm" />
            )}
          </div>
        )}

        {/* Citations Footer */}
        {message.citations && message.citations.length > 0 && (
          <div className="pt-2.5 mt-2 border-t border-slate-800/80 space-y-1.5">
            <div className="flex items-center space-x-1.5 text-[11px] font-semibold text-slate-400">
              <BookOpen className="w-3 h-3 text-cyan-400" />
              <span>{message.citations.some(citation => citation.kind === "answer_reference") ? "Sources referenced in answer:" : "Source excerpts:"}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {message.citations.map((citation, idx) => (
                <CitationPill
                  key={citation.id || idx}
                  citation={citation}
                  index={idx}
                  onClick={onCitationClick}
                  isActive={activeCitation?.id === citation.id}
                />
              ))}
            </div>
          </div>
        )}

        {/* Real-Time Telemetry & Confidence Metrics */}
        {isAssistant && message.metrics && !message.isStreaming && (
          <div className="pt-2 flex flex-wrap items-center gap-2 text-[10px] text-slate-500 font-mono">
            {message.metrics.tokensPerSecond && (
              <span className="flex items-center space-x-1 px-2 py-0.5 rounded-md bg-slate-950/60 border border-slate-800 text-cyan-400">
                <Zap className="w-2.5 h-2.5" />
                <span>{message.metrics.tokensPerSecond} tok/s</span>
              </span>
            )}
            {message.metrics.timeToFirstTokenMs && (
              <span className="flex items-center space-x-1 px-2 py-0.5 rounded-md bg-slate-950/60 border border-slate-800 text-indigo-400">
                <Clock className="w-2.5 h-2.5" />
                <span>{message.metrics.timeToFirstTokenMs}ms TTFT</span>
              </span>
            )}
            {message.metrics.totalTokens && (
              <span className="px-2 py-0.5 rounded-md bg-slate-950/60 border border-slate-800 text-slate-400">
                {message.metrics.totalTokens} tokens
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
