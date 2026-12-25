from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator

# Mirrored by frontend/src/lib/selection.ts; frontend/tests/selection.test.mjs fails if they differ.
MAX_SELECTED_DOCUMENTS = 20
MAX_COMPARED_DOCUMENTS = 10


class PageExtract(BaseModel):
    """Represents raw extracted text and metadata for a single PDF page."""
    page_number: int = Field(..., description="1-indexed page number")
    text: str = Field(..., description="Extracted text content from the page")
    char_count: int = Field(..., description="Total character count on the page")
    word_count: int = Field(..., description="Total word count on the page")


class DocumentItem(BaseModel):
    """Metadata schema representing an ingested document in the system."""
    id: str = Field(..., description="Unique document UUID")
    filename: str = Field(..., description="Stored sanitized filename on disk")
    original_filename: str = Field(..., description="Uploaded filename as shown to people. Never a path")
    file_size_bytes: int = Field(..., description="File size in bytes")
    page_count: int = Field(..., description="Total number of pages extracted")
    chunk_count: int = Field(default=0, description="Total vector chunks generated")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Ingestion timestamp")
    status: Literal["processing", "ready", "error", "deleting", "deleted"] = "ready"
    content_sha256: Optional[str] = None
    index_id: Optional[str] = None
    searchable: bool = False
    can_retry: bool = False
    needs_new_file: bool = Field(default=False, description="The stored file itself cannot be indexed, so trying again cannot help")
    can_delete: bool = True
    error_message: Optional[str] = Field(default=None, description="Error details if processing failed")
    summary: Optional[str] = Field(default=None, description="Brief summary or metadata preview")


class DocumentChunk(BaseModel):
    """Represents an individual text chunk indexed in ChromaDB."""
    chunk_id: str = Field(..., description="Unique chunk identifier, e.g. doc_id_chunk_0")
    doc_id: str = Field(..., description="Parent document UUID")
    doc_name: str = Field(..., description="Parent document original filename")
    chunk_index: int = Field(..., description="Zero-based index of chunk in document")
    page_number: int = Field(..., description="Source page number in PDF")
    content: str = Field(..., description="Raw text snippet in chunk")
    char_start: int = Field(default=0, description="Start character offset in page")
    char_end: int = Field(default=0, description="End character offset in page")
    chunking_version: Optional[str] = None
    similarity_score: Optional[float] = Field(default=None, description="Similarity score when retrieved")


class ChunkListResponse(BaseModel):
    """Response payload listing chunks of a specific document."""
    total: int
    doc_id: str
    chunks: List[DocumentChunk]


class DocumentQueryRequest(BaseModel):
    """Request payload for semantic vector search across document corpus."""
    query: str = Field(..., min_length=1, max_length=1500, description="Natural language search query")
    document_ids: Optional[List[str]] = Field(default=None, max_length=MAX_SELECTED_DOCUMENTS, description="Optional list of document UUIDs to filter")
    top_k: Optional[int] = Field(default=None, ge=1, le=20, description="Maximum number of relevant chunks to retrieve. Default: TOP_K_RETRIEVAL")
    score_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Minimum similarity score")


class DocumentQueryResponse(BaseModel):
    """Response payload returning retrieved semantic chunks and formatted context."""
    query: str
    total_results: int
    chunks: List[DocumentChunk]
    formatted_context: str = Field(default="", description="Consolidated context formatted with source page citations")


class ChatCitation(BaseModel):
    """Citation metadata identifying exact source document and page number for an answer."""
    id: str = Field(..., description="Unique citation identifier")
    doc_id: str = Field(..., description="Referenced document UUID")
    doc_name: str = Field(..., description="Original filename of referenced document")
    page_number: int = Field(..., description="1-indexed source page number")
    snippet: str = Field(..., description="Verifiable text passage from document")
    score: Optional[float] = Field(default=None, description="Retrieval similarity, not answer confidence")
    label: str = Field(..., description="Request-local source label, e.g. S1")
    chunk_id: str
    char_start: int = Field(..., ge=0, description="Inclusive snippet offset in extracted page text")
    char_end: int = Field(..., ge=0, description="Exclusive snippet offset in extracted page text")
    chunk_char_start: int = Field(..., ge=0)
    chunk_char_end: int = Field(..., ge=0)
    offset_basis: Literal["extracted_page_text"] = "extracted_page_text"
    kind: Literal["retrieved_context", "answer_reference", "quoted_excerpt"] = "retrieved_context"
    truncated_before: bool = False
    truncated_after: bool = False


class ChatQueryRequest(BaseModel):
    """Request payload for initiating a RAG conversation stream or query."""
    query: str = Field(..., min_length=1, max_length=1500, description="Natural language question")
    document_ids: Optional[List[str]] = Field(default=None, max_length=MAX_SELECTED_DOCUMENTS, description="Active document UUIDs to scope retrieval")
    top_k: Optional[int] = Field(default=None, ge=1, le=15, description="Number of context chunks to retrieve. Default: TOP_K_RETRIEVAL")
    score_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ChatStreamRequest(ChatQueryRequest):
    conversation_id: Optional[str] = Field(default=None, min_length=1, max_length=64,
        description="Accounts mode only: save the answer in this conversation, or use 'new' to start one")
    exact_wording: bool = Field(default=False, description="Search for the question as typed, without completing it from earlier questions")


class ChatQueryResponse(BaseModel):
    """Synchronous response payload for complete RAG answers."""
    query: str
    answer: str
    citations: List[ChatCitation] = Field(default_factory=list)
    chunks: List[DocumentChunk] = Field(default_factory=list)


class DocumentUploadResponse(BaseModel):
    """Response payload returned upon successful PDF upload and parsing."""
    message: str = Field(default="Document uploaded and processed successfully.")
    document: DocumentItem


class DocumentListResponse(BaseModel):
    """Response payload listing all active documents in the corpus."""
    total: int = Field(..., description="Total count of documents")
    documents: List[DocumentItem] = Field(default_factory=list)


class DocumentDeleteResponse(BaseModel):
    """Response payload returned upon document deletion."""
    message: str
    doc_id: str


class StructuredExtractionRequest(BaseModel):
    """Request payload for extracting structured JSON records from document context."""
    query: str = Field(..., min_length=1, max_length=1500, description="Extraction objective or query")
    document_ids: Optional[List[str]] = Field(default=None, max_length=MAX_SELECTED_DOCUMENTS, description="Active document UUIDs to scope retrieval")
    top_k: Optional[int] = Field(default=None, ge=1, le=15, description="Number of context chunks to retrieve. Default: TOP_K_RETRIEVAL")
    score_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Minimum similarity score, as for a question")
    schema_type: Literal["general_metrics", "entities", "executive_summary"] = Field(default="general_metrics", description="Target JSON schema structure: 'general_metrics', 'entities', or 'executive_summary'")


class StructuredExtractionResponse(BaseModel):
    verification: Literal["unverified_context"] = "unverified_context"
    """Response payload containing validated structured JSON output and citations."""
    query: str
    schema_type: str
    extracted_data: Dict[str, Any] = Field(default_factory=dict, description="Parsed structured JSON key-value records")
    citations: List[ChatCitation] = Field(default_factory=list)
    chunks: List[DocumentChunk] = Field(default_factory=list)


class DocumentCompareRequest(BaseModel):
    """Request payload for comparing findings and metrics across multiple documents."""
    document_ids: List[str] = Field(..., min_length=2, max_length=MAX_COMPARED_DOCUMENTS, description="List of at least two document UUIDs to compare")
    @field_validator('document_ids')
    @classmethod
    def distinct_documents(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('Select at least two distinct documents.')
        return value

    comparison_topic: str = Field(max_length=1500, description="What to compare. Needs at least one word to search for.")
    score_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Minimum similarity score, as for a question")
    top_k_per_doc: int = Field(default=3, ge=1, le=10, description="Number of context chunks to retrieve per document")


class ComparisonAspect(BaseModel):
    """Individual comparison point across analyzed documents."""
    aspect: str = Field(..., description="Topic or metric evaluated")
    document_details: Dict[str, str] = Field(..., description="Retrieved passages keyed by immutable document ID")
    key_contrast: str = Field(..., description="Summary of key difference or takeaway")


class DocumentCompareResponse(BaseModel):
    """Response payload containing side-by-side comparative analysis and grounded citations."""
    comparison_topic: str
    summary: str
    comparison_matrix: List[ComparisonAspect] = Field(default_factory=list)
    matrix_sources: List[ChatCitation] = Field(default_factory=list)
    documents_analyzed: List[str] = Field(default_factory=list)
    citations: List[ChatCitation] = Field(default_factory=list)
