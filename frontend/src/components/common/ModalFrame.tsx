"use client";
import { cn } from '@/lib/utils';
import { useEffect, useRef, type ReactNode } from 'react';

const CONTROLS = 'button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary,[tabindex]:not([tabindex="-1"])';

/** The one dialog behind every overlay: it has a name, keeps focus inside, closes on Escape and returns focus. */
export function ModalFrame({ children, label, onClose, initialFocus, className = '' }: {
  children: ReactNode; label: string; onClose: () => void; initialFocus?: string; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => { closeRef.current = onClose; }, [onClose]);
  const firstFocus = useRef(initialFocus);
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog) return;
    dialog.showModal();
    if (firstFocus.current) dialog.querySelector<HTMLElement>(firstFocus.current)?.focus();
    const cancel = (event: Event) => { event.preventDefault(); closeRef.current(); };
    dialog.addEventListener('cancel', cancel);
    return () => {
      dialog.removeEventListener('cancel', cancel); dialog.close();
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  return <dialog ref={ref} tabIndex={-1} aria-label={label} className={cn(className)} onKeyDown={event => {
    if (event.key !== 'Tab') return;
    const dialog = event.currentTarget;
    const controls = Array.from(dialog.querySelectorAll<HTMLElement>(CONTROLS)).filter(control => control.tabIndex >= 0 && control.checkVisibility());
    const first = controls[0], last = controls[controls.length - 1];
    if (!first) { event.preventDefault(); dialog.focus(); return; }
    const outside = !dialog.contains(document.activeElement) || document.activeElement === dialog;
    if (event.shiftKey && (document.activeElement === first || outside)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && (document.activeElement === last || outside)) { event.preventDefault(); first.focus(); }
  }}>{children}</dialog>;
}

export function DialogHead({ title, children, closeLabel, onClose }: { title: ReactNode; children?: ReactNode; closeLabel?: string; onClose?: () => void }) {
  return (
    <div className="dlg-head">
      <div><h2>{title}</h2>{children && <p className="small muted">{children}</p>}</div>
      {onClose && <button type="button" onClick={onClose} aria-label={closeLabel} className="btn">Close</button>}
    </div>
  );
}
