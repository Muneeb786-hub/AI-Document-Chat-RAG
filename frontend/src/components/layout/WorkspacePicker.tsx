import { Pick } from '@/components/common/Pick';
import type { Access } from '@/lib/access';

/** Where the documents are: the open workspace, or the kind of storage an access token opened. */
export function WorkspacePicker({ access }: { access: Access }) {
  if (access.kind === 'token') return <span className="small muted">{access.corpus}</span>;
  return (
    <Pick aria-label="Workspace" value={access.workspace.id} disabled={access.busy} onChange={event => access.switchTo(event.target.value)}>
      {access.account.workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </Pick>
  );
}
