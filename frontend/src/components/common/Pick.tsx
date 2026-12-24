import { ChevronDown } from 'lucide-react';
import type { SelectHTMLAttributes } from 'react';

export function Pick({ box = false, className = '', ...select }: { box?: boolean } & SelectHTMLAttributes<HTMLSelectElement>) {
  return <span className={`pick ${box ? 'box' : ''} ${className}`}><select {...select} /><ChevronDown aria-hidden className="icon" /></span>;
}
