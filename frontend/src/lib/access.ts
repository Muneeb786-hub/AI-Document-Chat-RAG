import type { Account, WorkspaceSummary } from './accounts';

/** How this person got in, and what they can do about it. Account sections of Settings exist only with accounts. */
export type Access =
  | { kind: 'token'; corpus: string; leave: () => void }
  | {
      kind: 'accounts'; account: Account; workspace: WorkspaceSummary; busy: boolean; error: string | null;
      switchTo: (id: string) => void; reload: () => Promise<void>; leave: () => void;
    };
