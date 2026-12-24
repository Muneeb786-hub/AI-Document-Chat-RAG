'use client';
import { ChevronRight } from 'lucide-react';
import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { ErrorText, TechnicalDetails } from '@/components/accounts/forms';
import { FileName } from '@/components/common/FileName';
import { DEMO_NOTICE, demoText, quotedPassages, type Turn } from '@/lib/answers';
import { saveFeedback } from '@/lib/api';
import { formatTimeAgo } from '@/lib/utils';
import type { ChatMessage, Citation } from '@/types/chat';

interface Props {
  turn: Turn;
  activeCitation: Citation | null;
  onCitationClick: (citation: Citation) => void;
  /** Absent while another answer is on its way, or without a selected document. */
  onAsk?: (question: string) => void;
  onAskExactly?: (question: string) => void;
}

const LONG_PASSAGE = 420;

function SourceLink({ citation, position, active, onClick }: { citation: Citation; position: number; active: boolean; onClick: (citation: Citation) => void }) {
  const label = citation.label || `S${position + 1}`;
  return (
    <button type="button" onClick={() => onClick(citation)} aria-pressed={active} title={citation.doc_name} aria-label={`${label} ${citation.doc_name} page ${citation.page_number}`} className="ref">
      <b>{label}</b><FileName>{citation.doc_name}</FileName><span className="pg">page {citation.page_number}</span>
    </button>
  );
}

function Passage({ citation }: { citation: Citation }) {
  const [open, setOpen] = useState(false);
  const long = citation.snippet.length > LONG_PASSAGE;
  return <>
    <blockquote className={long && !open ? 'clamp' : undefined}>{citation.truncated_before && '…'}{citation.snippet}{citation.truncated_after && '…'}</blockquote>
    {long && <button type="button" aria-expanded={open} onClick={() => setOpen(value => !value)} className="btn text more">{open ? 'Show less' : 'Show the whole passage'}</button>}
  </>;
}

function Answer({ message, question, activeCitation, onCitationClick, onAsk, onAskExactly }: { message: ChatMessage; question: string | null } & Omit<Props, 'turn'>) {
  const [copied, setCopied] = useState(false);
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(message.rating ?? null);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [feedbackSaved, setFeedbackSaved] = useState(false);
  const canVote = Boolean(message.feedbackDocumentIds?.length && !message.error && !message.isStreaming);
  const passages = quotedPassages(message);
  const demo = demoText(message);
  const links = (citations: Citation[]) => citations.map((citation, position) => <SourceLink key={citation.id || position} citation={citation} position={position} active={activeCitation?.id === citation.id} onClick={onCitationClick} />);

  const copy = () => navigator.clipboard.writeText(message.content).then(() => {
    setCopied(true); setTimeout(() => setCopied(false), 2000);
  }, () => setFeedbackError('Copying is blocked. Select the text and copy it.'));
  const vote = async (type: 'up' | 'down') => {
    if (!canVote || savingFeedback) return;
    const next = feedback === type ? null : type;
    setSavingFeedback(true); setFeedbackError(null); setFeedbackSaved(false);
    try {
      await saveFeedback(message.id, next, message.content, message.feedbackDocumentIds!);
      setFeedback(next); setFeedbackSaved(true);
    } catch (error) { setFeedbackError(error instanceof Error ? error.message : 'Unable to save feedback.'); }
    finally { setSavingFeedback(false); }
  };

  if (message.isStreaming && !message.content) return <>
    <p className="kind">Searching your documents…</p>
    <div aria-hidden className="waiting"><i style={{ width: '92%' }} /><i style={{ width: '78%' }} /><i style={{ width: '46%' }} /></div>
  </>;
  return (
    <div role={message.error ? 'alert' : undefined}>
      {message.searchedFor && (
        <p className="kind name">Searched for: <span className="text">{message.searchedFor}</span>{' '}
          {onAskExactly && message.typedQuestion && <button type="button" onClick={() => onAskExactly(message.typedQuestion!)} className="btn text">Ask my exact words instead</button>}
        </p>
      )}
      {message.followUpFailed && <p className="kind warn">Your earlier questions could not be used, so this searched for your exact words.</p>}
      {message.error && <p className="kind bad">This question was not fully answered.</p>}
      {demo !== null && <p className="kind">{DEMO_NOTICE}</p>}
      {passages ? <>
        {passages.map((citation, position) => <div key={citation.id || position} className="passage"><Passage citation={citation} />{links(passages)[position]}</div>)}
      </> : <>
        <div className="answer"><ReactMarkdown skipHtml disallowedElements={['img']}>{demo ?? message.content}</ReactMarkdown></div>
        {message.citations && message.citations.length > 0 && <div role="group" aria-label="Sources" className="sources">{links(message.citations)}</div>}
      </>}
      <TechnicalDetails references={message.references ?? []} />
      {!message.isStreaming && <div className="after">
        {message.error && onAsk && question && <button type="button" onClick={() => onAsk(question)} className="btn">Ask again</button>}
        {message.content && <button type="button" onClick={() => void copy()} className="btn">{copied ? 'Copied' : 'Copy'}</button>}
        {canVote && <>
          <button type="button" disabled={savingFeedback} aria-pressed={feedback === 'up'} aria-label="Mark response helpful" onClick={() => void vote('up')} className="btn">Helpful</button>
          <button type="button" disabled={savingFeedback} aria-pressed={feedback === 'down'} aria-label="Mark response needs review" onClick={() => void vote('down')} className="btn">Needs review</button>
        </>}
        {savingFeedback && <span role="status" className="tiny">Saving feedback…</span>}
        {feedbackSaved && <span role="status" className="tiny">{feedback ? 'Saved privately. This is your rating, not an accuracy check.' : 'Feedback removed.'}</span>}
      </div>}
      <ErrorText>{feedbackError}</ErrorText>
      {message.metrics && !message.isStreaming && <details className="advanced">
        <summary><ChevronRight aria-hidden className="icon" />Advanced</summary>
        <p className="tiny muted">Asked {formatTimeAgo(message.timestamp).toLowerCase()}.{message.metrics.timeToFirstTokenMs !== undefined && ` First words after ${message.metrics.timeToFirstTokenMs.toLocaleString('en')} ms.`}{message.metrics.durationMs !== undefined && ` Finished after ${message.metrics.durationMs.toLocaleString('en')} ms.`}{message.metrics.scoreThreshold !== undefined && ` Minimum match ${message.metrics.scoreThreshold.toFixed(2)}.`}</p>
      </details>}
    </div>
  );
}

export function ChatTurn({ turn: { question, answer }, ...rest }: Props) {
  return (
    <article className="turn" aria-label="Question and answer">
      {question && <h2 className="ask" title={new Date(question.timestamp).toLocaleString()}>{question.content}</h2>}
      {answer && <Answer key={answer.id} message={answer} question={question?.content ?? null} {...rest} />}
    </article>
  );
}
