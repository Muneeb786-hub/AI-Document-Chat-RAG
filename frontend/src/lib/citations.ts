import type { Citation } from '@/types/chat';
import type { DocumentChunk } from '@/types/document';

export function citationHighlight(chunk: DocumentChunk, citation: Citation | null) {
  if (!citation || chunk.chunk_id !== citation.chunk_id || citation.doc_id !== chunk.doc_id || citation.page_number !== chunk.page_number) return null;
  if (chunk.chunking_version !== 'page-spans-v2' || citation.offset_basis !== 'extracted_page_text') return null;
  const { char_start: start, char_end: end } = chunk;
  const from = citation.char_start;
  const to = citation.char_end;
  if (start === undefined || end === undefined || from === undefined || to === undefined) return null;
  // Backend offsets count Unicode code points, not JavaScript UTF-16 code units.
  const characters = Array.from(chunk.content);
  if (end - start !== characters.length || from < start || to > end || to <= from) return null;
  const match = characters.slice(from - start, to - start).join('');
  if (match !== citation.snippet) return null;
  return { before: characters.slice(0, from - start).join(''), match, after: characters.slice(to - start).join('') };
}
