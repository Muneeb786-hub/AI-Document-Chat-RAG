import json
import os

# Set before SQLite/Chroma singletons create files. This application owns its process.
os.umask(0o077)
from pathlib import Path
from typing import List, Literal, Union
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration settings validated via Pydantic v2."""

    model_config = SettingsConfigDict(
        env_file=(Path(__file__).resolve().parents[3] / ".env", Path(__file__).resolve().parents[2] / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Core Application Settings
    PROJECT_NAME: str = "AI Document Chat (RAG)"
    VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_V1_STR: str = "/api/v1"
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000

    APP_MODE: Literal["live", "demo"] = "live"
    ACCESS_MODE: Literal["token", "accounts"] = "token"
    SECURE_COOKIES: bool = True
    USER_CREDENTIALS: SecretStr = SecretStr("")
    LEGACY_OWNER_ID: str = ""
    WORKSPACE_ACCESS_TOKEN: SecretStr = SecretStr("")
    MAX_CONCURRENT_INGESTIONS: int = Field(default=2, ge=1, le=2)
    MAX_CONCURRENT_QUERIES: int = Field(default=8, ge=1, le=32)
    PDF_TIMEOUT_SECONDS: int = Field(default=20, ge=1, le=120)
    PDF_CPU_SECONDS: int = Field(default=10, ge=1, le=60)
    PDF_MEMORY_MB: int = Field(default=512, ge=128, le=2048)
    ALLOW_EXTERNAL_AI: bool = False
    FOLLOW_UP_QUESTIONS: bool = False
    # Both are needed before any paid call: the switch, and a ceiling above zero for the whole server.
    PAID_AI_ENABLED: bool = False
    MONTHLY_AI_BUDGET_USD: float = Field(default=0, ge=0, le=1000, allow_inf_nan=False)
    # Accounts mode only, for each workspace. Questions reset each calendar month (UTC); the rest counts what is kept now.
    WORKSPACE_MONTHLY_QUESTIONS: int = Field(default=500, ge=0)
    WORKSPACE_MAX_DOCUMENTS: int = Field(default=100, ge=0)
    WORKSPACE_MAX_STORAGE_MB: int = Field(default=500, ge=0)
    # Demonstration plans that admins switch between; see core/plans.py. Off: every workspace has the limits above.
    SIMULATED_BILLING: bool = False
    MAX_PDF_PAGES: int = Field(default=500, ge=1, le=5000)
    MAX_EXTRACTED_CHARACTERS: int = Field(default=2_000_000, ge=1000)

    @model_validator(mode="after")
    def isolate_demo_storage(self):
        if self.CHUNK_SIZE <= 0 or not 0 <= self.CHUNK_OVERLAP < self.CHUNK_SIZE:
            raise ValueError("CHUNK_OVERLAP must be nonnegative and smaller than a positive CHUNK_SIZE.")
        # Relative storage paths have one meaning even when Uvicorn's cwd changes.
        backend_directory = Path(__file__).resolve().parents[2]
        for field in ("CHROMA_PERSIST_DIRECTORY", "UPLOAD_DIRECTORY"):
            path = Path(getattr(self, field))
            if not path.is_absolute():
                path = backend_directory / path
            setattr(self, field, str(path.resolve()))
        if self.APP_MODE == "demo":
            self.CHROMA_PERSIST_DIRECTORY = str(Path(self.CHROMA_PERSIST_DIRECTORY) / "demo")
            self.UPLOAD_DIRECTORY = str(Path(self.UPLOAD_DIRECTORY) / "demo")
        return self

    def validate_runtime(self) -> None:
        if self.ACCESS_MODE == "accounts":
            self._validate_origins()
        token = self.WORKSPACE_ACCESS_TOKEN.get_secret_value()
        from app.core.identity import credentials
        users = credentials(self)
        if self.ACCESS_MODE == "token" and not users and (len(token) < 32 or token == "replace_with_a_random_token_of_at_least_32_characters"):
            raise RuntimeError("Set WORKSPACE_ACCESS_TOKEN to a random token of at least 32 characters.")
        if self.APP_MODE == "live" and (not self.OPENAI_API_KEY.strip() or self.OPENAI_API_KEY == "your_openai_api_key_here"):
            raise RuntimeError("Live mode requires OPENAI_API_KEY. Set APP_MODE=demo explicitly for offline excerpt retrieval.")
        if self.APP_MODE == "live" and self.EMBEDDING_PROVIDER != "openai":
            raise RuntimeError("Live mode currently supports EMBEDDING_PROVIDER=openai only.")

        if self.APP_MODE == "live" and not self.ALLOW_EXTERNAL_AI:
            raise RuntimeError("Live mode requires explicit ALLOW_EXTERNAL_AI=true approval of the outbound data policy.")
        if self.APP_MODE == "live" and self.PAID_AI_ENABLED:
            from app.core.spending import MODELS
            for name in (self.OPENAI_MODEL, self.EMBEDDING_MODEL):
                if name not in MODELS:
                    raise RuntimeError(f"The price of {name} is unknown, so MONTHLY_AI_BUDGET_USD cannot be enforced. Add it to app/core/spending.py.")

    def _validate_origins(self) -> None:
        """Session cookies need HTTPS, except when everything runs on this computer."""
        from urllib.parse import urlsplit
        for origin in self.BACKEND_CORS_ORIGINS:
            parts = urlsplit(origin)
            local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
            if parts.scheme != "https" and not (parts.scheme == "http" and local):
                raise RuntimeError("Accounts mode requires https origins in BACKEND_CORS_ORIGINS.")
            if not self.SECURE_COOKIES and not local:
                raise RuntimeError("SECURE_COOKIES=false is only for local development.")

    # AI Provider Settings
    OPENAI_API_KEY: str = Field(default="", description="OpenAI API Key")
    OPENAI_MODEL: str = Field(default="gpt-6-luna", description="LLM model identifier")
    OPENAI_TEMPERATURE: float = Field(default=0.2, ge=0.0, le=1.0)

    # Embedding Settings
    EMBEDDING_PROVIDER: str = Field(default="openai", description="'openai' or 'local'")
    EMBEDDING_MODEL: str = Field(default="text-embedding-3-small", description="Embedding model")
    EMBEDDING_DIMENSION: int = Field(default=1536, ge=1, le=3072)

    # RAG & Chunking Parameters
    CHUNK_SIZE: int = Field(default=1000, ge=1, le=12000, description="Target character size per chunk")
    CHUNK_OVERLAP: int = Field(default=150, ge=0, description="Sliding window overlap in characters")
    TOP_K_RETRIEVAL: int = Field(default=4, ge=1, le=20, description="Default number of chunks to retrieve")
    SIMILARITY_SCORE_THRESHOLD: float = Field(default=0.6, ge=0.0, le=1.0)

    EXACT_SEARCH_MAX_CHUNKS: int = Field(default=256, ge=0, le=512)
    MAX_DOCUMENT_CHUNKS: int = Field(default=10000, ge=1, le=50000)

    # Storage & Persistence Paths
    CHROMA_PERSIST_DIRECTORY: str = Field(default="./data/chroma_db", description="ChromaDB path")
    UPLOAD_DIRECTORY: str = Field(default="./data/uploads", description="Uploaded PDFs path")
    MAX_FILE_SIZE_MB: int = Field(default=25, ge=1, le=100, description="Maximum allowed PDF size in MB")

    # CORS Settings
    BACKEND_CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:3002",
    ]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            if not v.startswith("["):
                return [i.strip() for i in v.split(",") if i.strip()]
            try:
                return json.loads(v)
            except Exception:
                return [v]
        elif isinstance(v, (list, tuple)):
            return list(v)
        return []

    def ensure_directories(self) -> None:
        """Ensure necessary storage directories exist on disk."""
        from app.core.storage_privacy import secure_tree
        secure_tree(self.CHROMA_PERSIST_DIRECTORY)
        secure_tree(self.UPLOAD_DIRECTORY)


settings = Settings()
