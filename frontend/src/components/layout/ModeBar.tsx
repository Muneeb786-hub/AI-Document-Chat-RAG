import type { ReactNode } from 'react';

export function ModeBar({ mode, children }: { mode: 'live' | 'demo'; children: ReactNode }) {
  return (
    <div className={`shrink-0 px-4 py-2 text-xs flex flex-wrap items-center justify-between gap-2 ${mode === 'demo' ? 'bg-amber-950 text-amber-200' : 'bg-slate-900 text-slate-300'}`}>
      <span>{mode === 'demo' ? 'DEMO MODE · Isolated demo storage · Lexical retrieval and excerpts only · No AI generation' : 'LIVE MODE · Verified source quotations · Review original context'}</span>
      <div className="flex min-w-0 flex-wrap items-center gap-3">{children}</div>
    </div>
  );
}
