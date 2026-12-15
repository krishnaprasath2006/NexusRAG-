from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.recovery"), env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    serve_frontend: bool = False
    local_workspace_launch: bool = False
    owner_setup_on_launch: bool = False
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    database_url: str = "sqlite:///./data/nexusrag.db"
    upload_dir: Path = Path("./data/uploads")
    faiss_index_dir: Path = Path("./data/faiss")
    model_cache_dir: Path = Path("./data/model-cache")
    allowed_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    nexus_secret_key: str = ""
    nexusrag_bootstrap_token: str = ""
    # Optional email recovery; no network dependency during ordinary local use.
    smtp_host: str = ""
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_security: Literal["ssl", "starttls"] = "ssl"
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""
    max_upload_mb: int = 25
    max_files_per_kb: int = 100
    max_indexing_jobs: int = 1
    rag_profile: str = "lite"
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:1.5b-instruct-q4_K_M"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    enable_reranker: bool = False
    rag_chunk_chars: int = 2200
    rag_chunk_overlap_chars: int = 350
    rag_retrieval_candidates: int = 25
    rag_context_chars: int = 4500
    rag_max_output_tokens: int = 450
    rag_max_retry: int = 1
    model_threads: int = 2
    embedding_batch_size: int = 16
    models_offline: bool = False
    llm_num_ctx: int = 4096
    llm_num_gpu: int = 0

    @field_validator("rag_max_retry")
    @classmethod
    def bounded_retries(cls, value: int) -> int:
        if value not in {0, 1}:
            raise ValueError("RAG_MAX_RETRY must be 0 or 1")
        return value

    @field_validator("model_threads", "embedding_batch_size", "rag_context_chars", "rag_max_output_tokens", "llm_num_ctx")
    @classmethod
    def positive_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Resource limits must be positive")
        return value

    @property
    def origins(self) -> list[str]:
        return [value.strip() for value in self.allowed_origins.split(",") if value.strip()]

    @field_validator("backend_host")
    @classmethod
    def local_bind_only(cls, value: str) -> str:
        if value not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("NexusRAG binds to localhost only")
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def local_model_server_only(cls, value: str) -> str:
        parsed = urlparse(value)
        if (parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.username is not None or parsed.password is not None or parsed.query
                or parsed.fragment or parsed.path not in {"", "/"}):
            raise ValueError("Inference must use a localhost HTTP(S) Ollama origin")
        # Accessing port validates malformed/out-of-range port values.
        if parsed.port == 0:
            raise ValueError("Ollama port must be nonzero")
        return value.rstrip("/")

    def validate_secrets(self) -> None:
        if len(self.nexus_secret_key) < 32 or self.nexus_secret_key.startswith("replace-"):
            raise RuntimeError("NEXUS_SECRET_KEY must contain at least 32 characters; run scripts/new-secrets.ps1")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
