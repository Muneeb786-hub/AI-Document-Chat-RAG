import type { DocumentItem } from '@/types/document';

// Mirrors backend/app/models/schemas.py; frontend/tests/selection.test.mjs fails if they differ.
export const MAX_SELECTED_DOCUMENTS = 20;
export const MAX_COMPARED_DOCUMENTS = 10;

/** Selected IDs plus an explanation when a limit changed what the user asked for. */
export interface DocumentSelection { ids: string[]; notice: string | null }
export const EMPTY_SELECTION: DocumentSelection = { ids: [], notice: null };

const isSearchable = (document: DocumentItem) => document.searchable !== false;

export function toggleSelection(current: DocumentSelection, id: string): DocumentSelection {
  if (current.ids.includes(id)) return { ids: current.ids.filter(item => item !== id), notice: null };
  if (current.ids.length >= MAX_SELECTED_DOCUMENTS) {
    return { ids: current.ids, notice: `You can select up to ${MAX_SELECTED_DOCUMENTS} documents. Deselect one to add another.` };
  }
  return { ids: [...current.ids, id], notice: null };
}

/** Select an uploaded or rebuilt document if there is room; it stays in the library either way. */
export function selectAdded(current: DocumentSelection, document: DocumentItem): DocumentSelection {
  if (current.ids.includes(document.id)) return current;
  if (current.ids.length >= MAX_SELECTED_DOCUMENTS) {
    return { ids: current.ids, notice: `"${document.original_filename}" is saved but not selected, because ${MAX_SELECTED_DOCUMENTS} documents are already selected.` };
  }
  return { ids: [...current.ids, document.id], notice: null };
}

/** Keep the current choices and fill the remaining places in list order. */
export function selectAll(current: DocumentSelection, documents: DocumentItem[]): DocumentSelection {
  const available = documents.filter(isSearchable).map(document => document.id);
  const kept = current.ids.filter(id => available.includes(id));
  const ids = [...kept, ...available.filter(id => !kept.includes(id))].slice(0, MAX_SELECTED_DOCUMENTS);
  return { ids, notice: available.length > ids.length
    ? `Selected ${ids.length} of ${available.length} searchable documents. ${MAX_SELECTED_DOCUMENTS} is the maximum for one question.` : null };
}

export function removeFromSelection(current: DocumentSelection, id: string): DocumentSelection {
  return current.ids.includes(id) ? { ids: current.ids.filter(item => item !== id), notice: null } : current;
}

/** Drop documents that disappeared or stopped being searchable. */
export function pruneSelection(current: DocumentSelection, documents: DocumentItem[]): DocumentSelection {
  const ids = current.ids.filter(id => documents.some(document => document.id === id && isSearchable(document)));
  return ids.length === current.ids.length ? current : { ids, notice: null };
}
