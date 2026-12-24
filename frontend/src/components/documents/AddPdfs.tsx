'use client';
import { useRef, type ButtonHTMLAttributes } from 'react';

/** A button that opens the file chooser. It carries its own input, because a page behind a dialog cannot be used. */
export function AddPdfs({ onFiles, children = 'Add PDFs', ...button }: { onFiles: (files: File[]) => void } & ButtonHTMLAttributes<HTMLButtonElement>) {
  const input = useRef<HTMLInputElement>(null);
  return <>
    <button type="button" {...button} onClick={() => input.current?.click()}>{children}</button>
    <input ref={input} type="file" multiple hidden accept=".pdf,application/pdf" onChange={event => {
      const files = Array.from(event.target.files ?? []);
      event.target.value = '';
      if (files.length) onFiles(files);
    }} />
  </>;
}
