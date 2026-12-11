"use client";
import { cn } from '@/lib/utils';
import { useEffect, useRef, type ReactNode } from 'react';

export function ModalFrame({ children, label, onClose, initialFocus, className = '' }: {
  children:ReactNode; label:string; onClose:()=>void; initialFocus?:string; className?:string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => { closeRef.current = onClose; }, [onClose]);
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog) return;
    dialog.showModal();
    if (initialFocus) dialog.querySelector<HTMLElement>(initialFocus)?.focus();
    const cancel = (event:Event) => { event.preventDefault(); closeRef.current(); };
    dialog.addEventListener('cancel',cancel);
    return () => {
      dialog.removeEventListener('cancel',cancel); dialog.close();
      if (previous?.isConnected) previous.focus({preventScroll:true});
    };
  }, [initialFocus]);
  return <dialog ref={ref} aria-label={label} onKeyDown={event=>{
    if(event.key!=='Tab') return;
    const dialog=event.currentTarget;
    const controls=Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])'))
      .filter(control=>control.tabIndex>=0 && control.getClientRects().length>0);
    const first=controls[0], last=controls[controls.length-1];
    if(!first){event.preventDefault();dialog.focus();return;}
    if(event.shiftKey && (document.activeElement===first || !dialog.contains(document.activeElement))){event.preventDefault();last.focus();}
    else if(!event.shiftKey && (document.activeElement===last || !dialog.contains(document.activeElement))){event.preventDefault();first.focus();}
  }} className={cn("m-auto max-h-[95dvh] max-w-[95vw] border border-slate-700 rounded-xl bg-slate-950 text-slate-100 backdrop:bg-black/70",className)}>{children}</dialog>;
}
