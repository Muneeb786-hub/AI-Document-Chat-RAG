'use client';
import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';

export type MenuItem = 'separator' | { label: string; onSelect: () => void; danger?: boolean };

/** A button that opens a list of actions. The list is drawn beside its button, so it also works inside a dialog. */
export function Menu({ label, header, items, children, className = 'btn', disabled, title }: {
  label?: string; header?: ReactNode; items: MenuItem[]; children: ReactNode; className?: string; disabled?: boolean; title?: string;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const options = () => Array.from(menu.current?.querySelectorAll<HTMLElement>('[role=menuitem]') ?? []);
  const close = () => { setOpen(false); trigger.current?.focus({ preventScroll: true }); };

  const place = () => {
    if (!menu.current || !trigger.current) return;
    const button = trigger.current.getBoundingClientRect(), { offsetWidth: width, offsetHeight: height } = menu.current;
    const above = button.bottom + height + 8 > window.innerHeight;
    menu.current.style.left = `${Math.max(8, Math.min(button.right - width, window.innerWidth - width - 8))}px`;
    menu.current.style.top = `${above ? Math.max(8, button.top - height - 4) : button.bottom + 4}px`;
  };
  useLayoutEffect(() => {
    if (!open) return;
    place();
    menu.current?.querySelector<HTMLElement>('[role=menuitem]')?.focus({ preventScroll: true });
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !trigger.current?.contains(target)) setOpen(false);
    };
    document.addEventListener('pointerdown', outside, true);
    window.addEventListener('resize', place);
    return () => { document.removeEventListener('pointerdown', outside, true); window.removeEventListener('resize', place); };
  }, [open]);

  return <>
    <button ref={trigger} type="button" className={className} disabled={disabled} title={title} aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(value => !value)}>{children}</button>
    {open && <div ref={menu} className="menu" onKeyDown={event => {
      const all = options(), index = all.indexOf(document.activeElement as HTMLElement);
      const next = { ArrowDown: (index + 1) % all.length, ArrowUp: (index - 1 + all.length) % all.length, Home: 0, End: all.length - 1 }[event.key];
      if (next !== undefined) { event.preventDefault(); all[next].focus(); }
      // Stops here, so that Escape closes the menu and not the dialog around it.
      else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); }
      else if (event.key === 'Tab') { event.preventDefault(); event.stopPropagation(); close(); }
    }}>
      {header && <div className="head">{header}</div>}
      <div role="menu" aria-label={label ?? (typeof children === 'string' ? children : 'Actions')}>
        {items.map((item, index) => item === 'separator' ? <hr key={index} /> : (
          <button key={item.label} type="button" role="menuitem" tabIndex={-1} className={item.danger ? 'bad' : undefined} onClick={() => { close(); item.onSelect(); }}>{item.label}</button>
        ))}
      </div>
    </div>}
  </>;
}
