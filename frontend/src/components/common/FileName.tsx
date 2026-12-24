import { splitName } from '@/lib/fileName';

export function FileName({ children }: { children: string }) {
  const [start, end] = splitName(children);
  return <span className="cut"><span>{start}</span><wbr /><span>{end}</span></span>;
}
