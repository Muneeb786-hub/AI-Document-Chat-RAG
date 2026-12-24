export interface QueuedUpload { id: number; filename: string }

const MAX_BYTES = 25 * 1024 * 1024;

/** Splits chosen files into those worth sending and one message for each refused file. */
export function checkFiles<T extends { name: string; type: string; size: number }>(files: T[]): { accepted: T[]; refused: string[] } {
  const accepted: T[] = [];
  const refused: string[] = [];
  for (const file of files) {
    const problem = !file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf'
      ? 'Only PDF documents are supported for ingestion.'
      : file.size > MAX_BYTES ? 'File size exceeds the 25MB limit.' : null;
    if (problem) refused.push(files.length > 1 ? `${file.name}: ${problem}` : problem);
    else accepted.push(file);
  }
  return { accepted, refused };
}
