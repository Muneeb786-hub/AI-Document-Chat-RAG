import { request, responseError, workspaceFetch, type Role } from './api';

export interface WorkspaceSummary { id: string; name: string; role: Role }
export interface Account { id: string; email: string; display_name: string; workspaces: WorkspaceSummary[] }
export interface Member { id: string; email: string; display_name: string; status: 'invited' | 'active' | 'disabled'; role: Role }
export interface Invitation { id: string; email: string; role: Role; expires_at: number }
export interface InvitationDetails { workspace: string; email: string; role: Role; has_account: boolean }

export const ROLES: { value: Role; label: string; description: string }[] = [
  { value: 'reader', label: 'Reader', description: 'Reads and asks questions' },
  { value: 'editor', label: 'Editor', description: 'Also uploads, and deletes their own uploads' },
  { value: 'admin', label: 'Admin', description: 'Also deletes any document and manages members' },
];
export const PASSWORD_MIN = 15;
export const PASSWORD_MAX = 128;

export function passwordProblem(password: string, repeated: string): string | null {
  if (password.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters. Several unrelated words work well.`;
  if (password.length > PASSWORD_MAX) return `Use at most ${PASSWORD_MAX} characters.`;
  if (password !== repeated) return 'The two passwords do not match.';
  return null;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method, ...(body !== undefined && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
});
async function send(path: string, init: RequestInit): Promise<void> {
  const response = await workspaceFetch(path, init);
  if (!response.ok) throw await responseError(response);
}

/** The signed-in person, or null when nobody is signed in. */
export async function fetchAccount(): Promise<Account | null> {
  const response = await workspaceFetch('/api/v1/auth/me');
  if (response.status === 401) return null;
  if (!response.ok) throw await responseError(response);
  return response.json();
}
export const signIn = (email: string, password: string) => send('/api/v1/auth/sign-in', json('POST', { email, password }));
export const signOut = () => send('/api/v1/auth/sign-out', json('POST'));
export const changePassword = (current_password: string, new_password: string) =>
  send('/api/v1/auth/change-password', json('POST', { current_password, new_password }));
export const setPasswordFromLink = (action: 'activate' | 'reset-password', token: string, password: string) =>
  send(`/api/v1/auth/${action}`, json('POST', { token, password }));
export const fetchInvitation = (token: string) => request<InvitationDetails>('/api/v1/auth/invitation', json('POST', { token }));
export const acceptInvitation = (token: string, display_name: string, password: string) =>
  send('/api/v1/auth/accept-invitation', json('POST', { token, display_name, password }));
export const joinWorkspace = (token: string) => request<WorkspaceSummary>('/api/v1/auth/join', json('POST', { token }));

export const renameWorkspace = (name: string) => request<{ name: string }>('/api/v1/workspace', json('PATCH', { name }));
export const leaveWorkspace = () => send('/api/v1/workspace/leave', json('POST'));
export const fetchMembers = async () => (await request<{ members: Member[] }>('/api/v1/workspace/members')).members;
export const changeRole = (id: string, role: Role) => send(`/api/v1/workspace/members/${encodeURIComponent(id)}`, json('PATCH', { role }));
export const removeMember = (id: string) => send(`/api/v1/workspace/members/${encodeURIComponent(id)}`, json('DELETE'));
export const fetchInvitations = async () => (await request<{ invitations: Invitation[] }>('/api/v1/workspace/invitations')).invitations;
export const inviteMember = (email: string, role: Role) =>
  request<Invitation & { token: string }>('/api/v1/workspace/invitations', json('POST', { email, role }));
export const cancelInvitation = (id: string) => send(`/api/v1/workspace/invitations/${encodeURIComponent(id)}`, json('DELETE'));

/** Tabs may have different workspaces open, so the choice is remembered per tab. It is an ID, not a secret. */
const CHOICE = 'document-workspace';
export function rememberWorkspace(id: string): void { sessionStorage.setItem(CHOICE, id); }
export function chooseWorkspace(workspaces: WorkspaceSummary[]): WorkspaceSummary | null {
  const remembered = sessionStorage.getItem(CHOICE);
  return workspaces.find(workspace => workspace.id === remembered) ?? workspaces[0] ?? null;
}
