import { request } from './api';

export interface WorkspaceUsage {
  questions: { used: number; limit: number; resets_at: number };
  documents: { used: number; limit: number };
  storage_bytes: { used: number; limit: number };
  /** The plan in force, or null when simulated plans are off. */
  simulated_plan: string | null;
  live: boolean;
}
export interface UsageRow { label: string; text: string; used: number; limit: number; state: 'ok' | 'near' | 'full' }

export const fetchUsage = () => request<WorkspaceUsage>('/api/v1/workspace/usage');

const megabytes = (bytes: number) => (bytes / 1024 / 1024).toLocaleString('en', { maximumFractionDigits: 1 });
const count = (value: number) => value.toLocaleString('en');
const state = (used: number, limit: number) => used >= limit ? 'full' : used >= limit * 0.8 ? 'near' : 'ok';

export function usageRows({ questions, documents, storage_bytes: storage }: WorkspaceUsage): UsageRow[] {
  return [
    { label: 'Questions this month', text: `${count(questions.used)} of ${count(questions.limit)}`, ...questions, state: state(questions.used, questions.limit) },
    { label: 'Documents', text: `${count(documents.used)} of ${count(documents.limit)}`, ...documents, state: state(documents.used, documents.limit) },
    { label: 'Storage', text: `${megabytes(storage.used)} of ${megabytes(storage.limit)} MB`, ...storage, state: state(storage.used, storage.limit) },
  ];
}

/** The reset happens at midnight UTC, so the date is shown in UTC too. */
export const resetDate = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
