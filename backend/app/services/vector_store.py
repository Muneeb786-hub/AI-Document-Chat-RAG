import chromadb
from chromadb.errors import NotFoundError
import hashlib
import math
from pathlib import Path
from typing import List, Dict, Any, Optional

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import VectorStoreException
from app.models.schemas import DocumentChunk
from app.services.chunking_service import CHUNKING_VERSION


class ChromaVectorStore:
    """
    Manages persistent ChromaDB vector storage, collection indexing,
    and similarity retrieval for document chunks.
    """

    COLLECTION_NAME = "document_chunks"

    def __init__(self):
        # Quarantine legacy collections that may contain silent fallback vectors.
        identity = "demo-lexical-v1" if settings.APP_MODE == "demo" else f"openai:{settings.EMBEDDING_MODEL}"
        if settings.APP_MODE == "live":
            from app.core.data_policy import POLICY_VERSION
            identity += ":" + POLICY_VERSION
        identity += f":{settings.EMBEDDING_DIMENSION}:{CHUNKING_VERSION}:{settings.CHUNK_SIZE}:{settings.CHUNK_OVERLAP}"
        self.COLLECTION_NAME = "document_chunks_" + hashlib.sha256(identity.encode()).hexdigest()[:16]
        persist_dir = Path(settings.CHROMA_PERSIST_DIRECTORY)
        from app.core.storage_privacy import private_directory
        private_directory(persist_dir)

        try:
            # Initialize persistent local ChromaDB client
            from chromadb.config import Settings as ChromaSettings
            self.client = chromadb.PersistentClient(path=str(persist_dir), settings=ChromaSettings(
                chroma_api_impl='chromadb.api.rust.RustBindingsAPI', anonymized_telemetry=False))
            if type(self.client._server).__module__ != 'chromadb.api.rust':
                raise RuntimeError('Only embedded Rust vector storage is supported.')
            # Create or get collection with cosine similarity space
            self.collection = self.client.get_or_create_collection(
                name=self.COLLECTION_NAME, embedding_function=None,
                metadata={"hnsw:space": "cosine"},
            )
            logger.info(
                "ChromaDB persistent vector store initialized (Collection: '%s', Current items: %d)",
                self.COLLECTION_NAME,
                self.collection.count(),
            )
        except Exception as exc:
            logger.error("ChromaDB initialization failed (%s).", type(exc).__name__)
            raise VectorStoreException("Vector store initialization failed.") from exc

    def add_chunks(self, chunks: List[DocumentChunk], embeddings: List[List[float]]) -> None:
        """
        Index a batch of document chunks and their corresponding embeddings into ChromaDB.
        """
        if not chunks:
            return

        if len(chunks) != len(embeddings):
            raise VectorStoreException("Mismatched count between chunks and embedding vectors.")

        ids = [chunk.chunk_id for chunk in chunks]
        documents = [chunk.content for chunk in chunks]
        metadatas = [
            {
                "doc_id": chunk.doc_id,
                "doc_name": chunk.doc_name,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "char_start": chunk.char_start,
                "char_end": chunk.char_end,
                "chunking_version": chunk.chunking_version or "legacy",
            }
            for chunk in chunks
        ]

        try:
            batch_size = self.client.get_max_batch_size()
            for start in range(0, len(chunks), batch_size):
                batch = slice(start, start + batch_size)
                self.collection.upsert(
                    ids=ids[batch],
                    documents=documents[batch],
                    embeddings=embeddings[batch],
                    metadatas=metadatas[batch],
                )
            logger.info("Indexed %d chunks in ChromaDB.", len(chunks))
        except Exception as exc:
            logger.error("Vector indexing failed (%s).", type(exc).__name__)
            raise VectorStoreException("This document could not be indexed. Try again.", {"reason": "index_write"}) from exc

    def _exact_small_scope(self, query_embedding, where_clause, top_k):
        """Bounded exact cosine avoids ANN misses/pending-index gaps in small scopes.

        Fetch at most cap+1 rows, never an unbounded corpus scan. Larger scopes
        keep the existing approximate query path and its bounded candidates.
        """
        cap = settings.EXACT_SEARCH_MAX_CHUNKS
        if cap == 0:
            return None
        rows = self.collection.get(where=where_clause, limit=cap+1,
                                   include=['documents','metadatas','embeddings'])
        if len(rows['ids']) > cap:
            return None
        if not rows['ids']:
            return {'ids':[[]], 'documents':[[]], 'metadatas':[[]], 'distances':[[]]}
        import numpy as np
        vectors=np.asarray(rows['embeddings'],dtype=float)
        query=np.asarray(query_embedding,dtype=float)
        if (query.ndim != 1 or vectors.shape != (len(rows['ids']),len(query))
                or not np.isfinite(vectors).all() or not np.isfinite(query).all()):
            raise ValueError('Invalid exact-search embeddings')
        norms=np.linalg.norm(vectors,axis=1)
        query_norm=np.linalg.norm(query)
        if query_norm == 0 or (norms == 0).any():
            raise ValueError('Invalid zero embeddings')
        distances=1-np.clip((vectors @ query)/(norms*query_norm),-1,1)
        positions=sorted(range(len(rows['ids'])),key=lambda i:(distances[i],rows['ids'][i]))[:top_k]
        return {'ids':[[rows['ids'][i] for i in positions]],
                'documents':[[rows['documents'][i] for i in positions]],
                'metadatas':[[rows['metadatas'][i] for i in positions]],
                'distances':[[float(distances[i]) for i in positions]]}

    def query_similar_chunks(
        self,
        query_embedding: List[float],
        doc_ids: Optional[List[str]] = None,
        top_k: int = 4,
    ) -> List[DocumentChunk]:
        """
        Query ChromaDB for the top-k most similar chunks matching a query vector.

        Args:
            query_embedding: Float vector of the embedded user query.
            doc_ids: Optional list of document UUIDs to filter retrieval.
            top_k: Number of most similar chunks to return.

        Returns:
            List of DocumentChunk instances ordered by similarity score.
        """
        if doc_ids == []:
            return []
        if self.collection.count() == 0:
            logger.info("ChromaDB collection is empty. Returning 0 chunks.")
            return []

        where_clause = None
        if doc_ids and len(doc_ids) == 1:
            where_clause = {"doc_id": doc_ids[0]}
        elif doc_ids and len(doc_ids) > 1:
            where_clause = {"doc_id": {"$in": doc_ids}}

        try:
            results = self._exact_small_scope(query_embedding, where_clause, top_k)
            if results is None:
                results = self.collection.query(
                    query_embeddings=[query_embedding],
                    n_results=min(top_k, self.collection.count()),
                    where=where_clause,
                    include=["documents", "metadatas", "distances"],
                )

            retrieved_chunks: List[DocumentChunk] = []

            if results and results["ids"] and len(results["ids"][0]) > 0:
                ids = results["ids"][0]
                docs = results["documents"][0]
                metas = results["metadatas"][0]
                distances = results["distances"][0]

                for idx in range(len(ids)):
                    meta = metas[idx]
                    # Use actual cosine similarity; negative similarity is not relevant.
                    if distances is None or len(distances) != len(ids):
                        raise ValueError("Vector distances are missing")
                    distance = float(distances[idx])
                    if not math.isfinite(distance) or not -1e-6 <= distance <= 2.0 + 1e-6:
                        raise ValueError("Vector distance is invalid")
                    similarity_score = max(0.0, min(1.0, 1.0 - distance))

                    chunk = DocumentChunk(
                        chunk_id=ids[idx],
                        doc_id=meta["doc_id"],
                        doc_name=meta["doc_name"],
                        chunk_index=meta["chunk_index"],
                        page_number=meta["page_number"],
                        content=docs[idx],
                        char_start=meta.get("char_start", 0),
                        char_end=meta.get("char_end", 0),
                        chunking_version=meta.get("chunking_version"),
                        similarity_score=round(similarity_score, 4),
                    )
                    retrieved_chunks.append(chunk)

            return retrieved_chunks

        except Exception as exc:
            logger.error("Vector query failed (%s).", type(exc).__name__)
            raise VectorStoreException("The search did not work. Try again.", {"reason": "vector_search"}) from exc

    def get_chunks_by_document(self, doc_id: str, collection_name: Optional[str] = None) -> List[DocumentChunk]:
        """Fetch all chunks belonging to a specific document ID."""
        try:
            collection = self._collection(collection_name)
            results = collection.get(
                where={"doc_id": doc_id},
                include=["documents", "metadatas"],
            )
            chunks: List[DocumentChunk] = []
            if results and results["ids"]:
                for idx in range(len(results["ids"])):
                    meta = results["metadatas"][idx]
                    chunks.append(
                        DocumentChunk(
                            chunk_id=results["ids"][idx],
                            doc_id=meta["doc_id"],
                            doc_name=meta["doc_name"],
                            chunk_index=meta["chunk_index"],
                            page_number=meta["page_number"],
                            content=results["documents"][idx],
                            char_start=meta.get("char_start", 0),
                            char_end=meta.get("char_end", 0),
                        chunking_version=meta.get("chunking_version"),
                        )
                    )
            # Sort by chunk_index
            return sorted(chunks, key=lambda x: x.chunk_index)

        except Exception as exc:
            logger.error("Vector read failed (%s).", type(exc).__name__)
            raise VectorStoreException("The source text could not be read. Try again.", {"reason": "index_read"}) from exc

    def delete_chunks_by_document(self, doc_id: str, collection_name: Optional[str] = None) -> None:
        """Purge all vector entries belonging to a specific document from ChromaDB."""
        try:
            collection = self._collection(collection_name)
            collection.delete(where={"doc_id": doc_id})
            if self.count_document_chunks(doc_id, collection_name):
                raise RuntimeError("Vector deletion verification failed")
            logger.info("Purged vector embeddings from ChromaDB for doc_id '%s'", doc_id)
        except NotFoundError:
            return  # An absent versioned collection has no vectors to delete.
        except Exception as exc:
            logger.error("Vector deletion failed (%s).", type(exc).__name__)
            raise VectorStoreException("The document could not be deleted completely. Try again.", {"reason": "index_delete"}) from exc


    def _collection(self, name: Optional[str] = None):
        return self.collection if name is None or name == self.COLLECTION_NAME else self.client.get_collection(name)

    def count_document_chunks(self, doc_id: str, collection_name: Optional[str] = None) -> int:
        try:
            return len(self._collection(collection_name).get(where={"doc_id": doc_id}, include=[])["ids"])
        except NotFoundError:
            return 0
        except Exception as exc:
            raise VectorStoreException("The document index could not be checked. Try again.", {"reason": "index_count"}) from exc

    def document_ids(self) -> set[str]:
        """Enumerate only the current versioned collection for P0 metadata recovery."""
        ids = set()
        offset = 0
        while True:
            result = self.collection.get(limit=500, offset=offset, include=["metadatas"])
            ids.update(meta["doc_id"] for meta in result["metadatas"])
            if len(result["ids"]) < 500:
                return ids
            offset += 500


vector_store = ChromaVectorStore()
