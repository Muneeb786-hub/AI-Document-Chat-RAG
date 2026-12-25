export interface DocumentChunk {
  chunk_id: string;
  doc_id: string;
  chunk_index: number;
  page_number: number;
  content: string;
  char_start?: number;
  char_end?: number;
  similarity_score?: number;
  chunking_version?: string;
}

export interface DocumentItem {
  id: string;
  filename: string;
  original_filename: string;
  file_size_bytes: number;
  page_count: number;
  chunk_count: number;
  created_at: string;
  status: 'processing' | 'ready' | 'error' | 'deleting' | 'deleted';
  searchable?: boolean;
  can_retry?: boolean;
  /** The stored file itself cannot be indexed, so it is never offered for another try. */
  needs_new_file?: boolean;
  can_delete?: boolean;
  content_sha256?: string;
  index_id?: string;
  error_message?: string;
  summary?: string;
}

export interface UploadProgress {
  filename: string;
  progress: number;
  status: 'uploading' | 'extracting' | 'chunking' | 'embedding' | 'ready' | 'error';
  errorMessage?: string;
}
