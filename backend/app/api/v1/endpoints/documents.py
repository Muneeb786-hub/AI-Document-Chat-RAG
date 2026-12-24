import asyncio
from typing import Dict
from fastapi import APIRouter, File, UploadFile, Depends, status, HTTPException

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import InvalidFileException
from app.core.security import display_filename
from app.services.pdf_service import pdf_service
from app.core.rate_limiter import rate_limit_upload_dependency, rate_limit_chat_dependency
from app.services.usage_service import CountedQuestion, counted_question
from app.models.schemas import (
    DocumentItem,
    ChunkListResponse,
    DocumentQueryRequest,
    DocumentQueryResponse,
    DocumentUploadResponse,
    DocumentListResponse,
    DocumentDeleteResponse,
    DocumentCompareRequest,
    DocumentCompareResponse,
)
from app.services.ranking_service import tokens
from app.services.retrieval_service import retrieval_service
from app.services.document_service import document_service

router = APIRouter()


def get_document_store() -> Dict[str, DocumentItem]:
    """Compatibility snapshot backed by persistent records, never process-local state."""
    return {document.id: document for document in document_service.documents()}


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_upload_dependency)],
    summary="Upload, Extract, Chunk & Index PDF",
    description="Uploads a PDF, extracts pages, chunks text with sliding-window overlap, embeds vectors, and indexes in ChromaDB.",
)
async def upload_document(
    file: UploadFile = File(..., description="Multipart PDF file to process"),
) -> DocumentUploadResponse:
    # 1. Clean the displayed filename and validate extension
    original_filename = display_filename(file.filename or "uploaded_document.pdf")
    if not original_filename.lower().endswith(".pdf"):
        raise InvalidFileException("Only PDF files can be added.", {"reason": "extension"})

    # 2. Read content & validate file size limit
    try:
        max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
        content = await file.read(max_bytes + 1)
    except Exception as exc:
        logger.error("Failed to read uploaded stream (%s).", type(exc).__name__)
        raise InvalidFileException("The file did not arrive completely. Try again.", {"reason": "read"})

    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise InvalidFileException(
            f"This file is larger than the {settings.MAX_FILE_SIZE_MB} MB limit.", {"reason": "size"},
        )

    if len(content) == 0:
        raise InvalidFileException("This file is empty.", {"reason": "empty"})

    # 3. Validate binary header magic bytes (%PDF-)
    await asyncio.to_thread(pdf_service.validate_bytes, content)

    document = await document_service.ingest(content, original_filename)
    return DocumentUploadResponse(
        message="Document successfully processed, chunked, and indexed in vector store.", document=document,
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Uploaded Documents",
    description="Returns metadata for all documents currently indexed in the application.",
)
async def list_documents() -> DocumentListResponse:
    docs = document_service.documents()
    return DocumentListResponse(total=len(docs), documents=docs)


@router.get(
    "/{doc_id}/chunks",
    response_model=ChunkListResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect Document Chunks",
    description="Returns all indexed vector chunks and page positions for a specific document.",
)
async def get_document_chunks(doc_id: str) -> ChunkListResponse:
    chunks = await document_service.chunks(doc_id)
    return ChunkListResponse(total=len(chunks), doc_id=doc_id, chunks=chunks)


@router.post(
    "/query",
    response_model=DocumentQueryResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat_dependency)],
    summary="Semantic Vector Search",
    description="Performs semantic similarity retrieval across indexed document chunks and returns formatted context.",
)
async def query_documents(payload: DocumentQueryRequest) -> DocumentQueryResponse:
    chunks, context = await retrieval_service.retrieve_relevant_chunks(
        query=payload.query,
        document_ids=payload.document_ids,
        top_k=payload.top_k,
        score_threshold=payload.score_threshold,
    )

    return DocumentQueryResponse(
        query=payload.query,
        total_results=len(chunks),
        chunks=chunks,
        formatted_context=context,
    )


@router.delete(
    "/{doc_id}",
    response_model=DocumentDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Ingested Document & Vectors",
    description="Removes document from disk storage and purges vector embeddings from ChromaDB.",
)
async def delete_document(doc_id: str) -> DocumentDeleteResponse:
    await document_service.delete(doc_id)

    return DocumentDeleteResponse(
        message="Document and associated vector embeddings purged successfully.",
        doc_id=doc_id,
    )


@router.post(
    "/{doc_id}/retry", response_model=DocumentUploadResponse,
    dependencies=[Depends(rate_limit_upload_dependency)], summary="Retry Document Ingestion",
)
async def retry_document(doc_id: str, force: bool = False) -> DocumentUploadResponse:
    document = await document_service.retry(doc_id, force=force)
    return DocumentUploadResponse(message="Document ingestion completed successfully.", document=document)


@router.post(
    "/sample",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_upload_dependency)],
    summary="Load Demo Technical Specification Document",
    description="Automatically builds and indexes a multi-page sample paper for instant semantic search and citation testing.",
)
async def load_sample_document() -> DocumentUploadResponse:
    if settings.APP_MODE != "demo":
        raise HTTPException(409, "Sample loading is available only in explicit demo mode.")
    import fitz

    # Build 4-page sample PDF in memory
    doc = fitz.open()

    p1 = doc.new_page()
    p1.insert_textbox(
        fitz.Rect(50, 50, 545, 790),
        "Demo Transformer Excerpts (Synthetic Sample)\n\n"
        "1. Abstract & Introduction\n"
        "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks "
        "that include an encoder and a decoder. The Transformer proposes a model architecture eschewing recurrence "
        "and instead relying entirely on an attention mechanism to draw global dependencies between input and output.\n\n"
        "2. Background\n"
        "Recurrent neural networks compute hidden states sequentially along symbol positions, which inherently precludes "
        "parallelization within training examples. Attention mechanisms have become an integral part of compelling sequence modeling, "
        "allowing modeling of dependencies without regard to their distance in input or output sequences.",
        fontsize=11,
    )

    p2 = doc.new_page()
    p2.insert_textbox(
        fitz.Rect(50, 50, 545, 790),
        "3. Multi-Head Attention Architecture\n"
        "An attention function can be described as mapping a query and a set of key-value pairs to an output.\n"
        "Scaled Dot-Product Attention is computed as: Attention(Q, K, V) = softmax(Q * K^T / sqrt(d_k)) * V.\n\n"
        "Instead of performing a single attention function with d_model-dimensional queries, keys, and values, "
        "we found it beneficial to linearly project queries, keys, and values h times with different, learned linear projections "
        "to d_k, d_k, and d_v dimensions respectively. MultiHead(Q, K, V) = Concat(head_1, ..., head_h) * W^O.",
        fontsize=11,
    )

    p3 = doc.new_page()
    p3.insert_textbox(
        fitz.Rect(50, 50, 545, 790),
        "4. Position-wise Feed-Forward Networks & Positional Encoding\n"
        "In addition to attention sub-layers, each of the layers in our encoder and decoder contains a fully connected "
        "feed-forward network: FFN(x) = max(0, x * W1 + b1) * W2 + b2.\n\n"
        "Since our model contains no recurrence and no convolution, in order for the model to make use of the order of the sequence, "
        "we must inject some information about the relative or absolute positions of the tokens in the sequence.\n"
        "We use sine and cosine functions of different frequencies: PE(pos, 2i) = sin(pos / 10000^(2i/d_model)).",
        fontsize=11,
    )

    p4 = doc.new_page()
    p4.insert_textbox(
        fitz.Rect(50, 50, 545, 790),
        "5. Experimental Results & Performance Benchmarks\n"
        "On the WMT 2014 English-to-German translation task, the big transformer model establishes a new state-of-the-art BLEU score of 28.4, "
        "outperforming the best existing models by over 2.0 BLEU.\n"
        "On the WMT 2014 English-to-French translation task, our model establishes a state-of-the-art BLEU score of 41.8.\n\n"
        "6. Conclusion & Future Directions\n"
        "The Transformer is the first sequence transduction model based entirely on self-attention, replacing recurrent layers. "
        "Training was completed on 8 NVIDIA P100 GPUs in 3.5 days for the base model.",
        fontsize=11,
    )

    pdf_bytes = doc.tobytes()
    doc.close()

    from io import BytesIO
    return await upload_document(UploadFile(filename="demo_transformer_excerpt.pdf", file=BytesIO(pdf_bytes)))


@router.post(
    "/compare",
    response_model=DocumentCompareResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat_dependency)],
    summary="Cross-Document Comparative Analysis",
    description="Compares findings, metrics, and methodology across two or more selected documents.",
)
async def compare_documents_endpoint(payload: DocumentCompareRequest, question: CountedQuestion = Depends(counted_question)) -> DocumentCompareResponse:
    from app.services.rag_service import rag_service

    if len(payload.document_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least two document IDs are required for cross-document comparison.",
        )

    # Checked here, so that a topic without a searchable word is neither counted nor sent anywhere.
    if not tokens(payload.comparison_topic):
        raise HTTPException(422, "Enter a topic to compare, such as how long backups are kept.")

    for d_id in payload.document_ids:
        record = document_service.repository.get(d_id)
        if record is None or record.document.status != "ready":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID '{d_id}' not found in registered corpus.",
            )

    async with question:
        return await rag_service.compare_documents(
            document_ids=payload.document_ids,
            comparison_topic=payload.comparison_topic,
            top_k_per_doc=payload.top_k_per_doc,
            score_threshold=payload.score_threshold,
        )
