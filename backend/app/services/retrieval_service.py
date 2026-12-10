import asyncio
from app.core.diagnostics import measured, stage_timer
from typing import List, Optional, Tuple
from app.core.config import settings
from app.core.logging import logger
from app.models.schemas import DocumentChunk
from app.services.embedding_service import embedding_service
from app.services.vector_store import vector_store
from app.services.document_repository import document_repository
from app.services.citation_service import citation_service
from app.services.ranking_service import rerank_chunks


class RetrievalService:
    """
    Orchestrates semantic retrieval across indexed document chunks in ChromaDB,
    applying similarity thresholding and structured context assembly for RAG pipelines.
    """

    def __init__(self):
        self.default_top_k = settings.TOP_K_RETRIEVAL
        self.default_threshold = settings.SIMILARITY_SCORE_THRESHOLD

    def format_context_blocks(self, chunks: List[DocumentChunk], query: str = '') -> str:
        sources = citation_service.generate_grounded_citations(chunks, query=query)
        return citation_service.format_sources(sources)

    @measured('retrieval')
    async def retrieve_relevant_chunks(
        self,
        query: str,
        document_ids: Optional[List[str]] = None,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
    ) -> Tuple[List[DocumentChunk], str]:
        """
        Execute semantic search for a query and return top-k chunks with consolidated context.

        Args:
            query: The user prompt or natural language question.
            document_ids: Optional list of document IDs to scope search.
            top_k: Maximum number of chunks to return (default: settings.TOP_K_RETRIEVAL).
            score_threshold: Optional minimum similarity score cutoff.

        Returns:
            Tuple containing:
            - Filtered list of DocumentChunk instances ordered by hybrid relevance.
            - Formatted context string ready for LLM prompt injection.
        """
        query_str = query.strip()
        if document_ids == []:
            return [], ""
        if not query_str:
            return [], ""

        k = top_k or self.default_top_k
        min_score = score_threshold if score_threshold is not None else self.default_threshold

        logger.info("Executing retrieval (top_k=%d, selected_documents=%s)", k, len(document_ids) if document_ids is not None else "all")

        eligible_ids = document_repository.ready_ids(vector_store.COLLECTION_NAME, document_ids)
        if not eligible_ids:
            return [], ""

        # 1. Generate query embedding
        with stage_timer('query_embedding'):
            query_embedding = await embedding_service.embed_query(query_str)

        # 2. Retrieve a bounded candidate pool before applying the requested result limit.
        candidate_k = max(k, min(80, k * 4))
        # All candidates remain scoped to durable, ready documents in this index.
        with stage_timer('vector_search'):
            raw_chunks = await asyncio.to_thread(vector_store.query_similar_chunks,
                query_embedding=query_embedding,
                doc_ids=eligible_ids,
                top_k=candidate_k,
            )

        # 3. Apply score thresholding (if specified > 0.0)
        still_ready = set(document_repository.ready_ids(vector_store.COLLECTION_NAME, [chunk.doc_id for chunk in raw_chunks]))
        filtered_chunks: List[DocumentChunk] = []
        for chunk in raw_chunks:
            if chunk.doc_id not in still_ready or chunk.doc_id not in eligible_ids:
                continue
            if chunk.similarity_score is None or not min_score <= chunk.similarity_score <= 1.0:
                continue
            filtered_chunks.append(chunk)

        # 4. Exact query terms can distinguish near-identical policy documents.
        # Thresholds still use the original cosine score; reranking never revives rejected evidence.
        filtered_chunks = rerank_chunks(query_str, filtered_chunks)[:k]

        # 5. Format context blocks
        formatted_context = self.format_context_blocks(filtered_chunks, query_str)

        logger.info("Retrieved %d relevant chunks for query.", len(filtered_chunks))

        return filtered_chunks, formatted_context


retrieval_service = RetrievalService()
