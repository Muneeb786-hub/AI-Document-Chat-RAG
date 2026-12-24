import { DEFAULT_RAG_SETTINGS, type RAGSettings } from '@/types/chat';
import { useId } from 'react';
import { setTheme, useTheme } from '@/lib/theme';

function Slider({ label, hint, value, text, ...input }: { label: string; hint: string; value: number; text: string } & Omit<React.InputHTMLAttributes<HTMLInputElement>, 'value'>) {
  const id = useId();
  return (
    <div className="setting">
      <div className="l"><label htmlFor={id}>{label}</label><output htmlFor={id}>{text}</output></div>
      <input id={id} type="range" value={value} aria-describedby={`${id}-hint`} {...input} />
      <p id={`${id}-hint`} className="small muted">{hint}</p>
    </div>
  );
}

export function PreferencesSection({ applied, draft, onDraft, onApply }: { applied: RAGSettings; draft: RAGSettings; onDraft: (settings: RAGSettings) => void; onApply: () => void }) {
  const theme = useTheme();
  const changed = draft.topK !== applied.topK || draft.scoreThreshold !== applied.scoreThreshold || draft.temperature !== applied.temperature;
  return <>
    <section aria-labelledby="search-heading" className="part first">
      <h3 id="search-heading">Search</h3>
      <p className="small muted">Used for your questions until this page is reloaded.</p>
      <form className="wide" onSubmit={event => { event.preventDefault(); onApply(); }}>
        <Slider label="Passages per question" hint="More passages cover more ground and take longer to read." min={1} max={10} step={1}
          value={draft.topK} text={String(draft.topK)} onChange={event => onDraft({ ...draft, topK: Number(event.target.value) })} />
        <Slider label="Minimum match" hint="At 0 every passage counts. Raise it to leave out weak matches, also in comparisons." min={0} max={0.8} step={0.05}
          value={draft.scoreThreshold} text={draft.scoreThreshold.toFixed(2)} onChange={event => onDraft({ ...draft, scoreThreshold: Number(event.target.value) })} />
        <Slider label="Wording variation" hint="Live answers only. A low value does not guarantee accuracy." min={0} max={1} step={0.05}
          value={draft.temperature} text={draft.temperature.toFixed(2)} onChange={event => onDraft({ ...draft, temperature: Number(event.target.value) })} />
        <p role="status" className="small mt-4">{changed && 'Not used yet. Choose Apply to search with these values.'}</p>
        <div className="actions mt-4">
          <button className="btn primary">Apply</button>
          <button type="button" onClick={() => onDraft(DEFAULT_RAG_SETTINGS)} className="btn">Reset to defaults</button>
        </div>
      </form>
    </section>
    <fieldset className="part">
      <legend className="sr">Appearance</legend>
      <h3 aria-hidden>Appearance</h3>
      <div className="radios">{(['light', 'dark'] as const).map(value => (
        <label key={value}><input type="radio" name="theme" value={value} checked={theme === value} onChange={() => setTheme(value)} />{value === 'light' ? 'Light' : 'Dark'}</label>
      ))}</div>
    </fieldset>
    <section aria-labelledby="keyboard-heading" className="part">
      <h3 id="keyboard-heading">Keyboard</h3>
      <dl className="small mt-1"><dt>All commands</dt><dd>⌘K or Ctrl+K</dd><dt>Documents</dt><dd>⌘B or Ctrl+B</dd></dl>
    </section>
    <section aria-labelledby="about-heading" className="part">
      <h3 id="about-heading">About</h3>
      <a href="https://github.com/Muneeb786-hub/AI-Document-Chat-RAG" target="_blank" rel="noreferrer" className="btn text">Source code on GitHub</a>
    </section>
  </>;
}
