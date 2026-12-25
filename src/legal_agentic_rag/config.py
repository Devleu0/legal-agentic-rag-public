import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from legal_agentic_rag.llm import provider as llm_provider

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)
logger = logging.getLogger(__name__)

# Text models are Claude only (llm.py); these OpenAI model settings are no longer read.
LEGACY_MODEL_VARIABLES = ("OPENAI_MODEL", "OPENAI_ANSWER_MODEL", "OPENAI_VERIFY_MODEL")


def _project_path(name: str, default: str) -> Path:
    value = Path(os.getenv(name, default))
    return value if value.is_absolute() else PROJECT_ROOT / value


@dataclass(frozen=True)
class Settings:
    # Embeddings only (text-embedding-3-small); every text model is Claude.
    openai_api_key: str | None
    # The Claude model for every text call that has no model of its own below.
    chat_model: str
    embedding_model: str
    admin_api_key: str | None
    web_search_enabled: bool
    question_rewrite: bool
    verify_sources: bool
    trust_threshold: float
    raw_markdown_dir: Path
    processed_dir: Path
    graph_path: Path
    chunk_store_path: Path
    qdrant_url: str
    qdrant_collection: str
    qdrant_storage_dir: Path
    audit_db_path: Path
    web_origins: list[str]
    # /query and /case requests per client per minute; 0 turns the limit off.
    query_rate_limit: int = 0
    # Audit events older than this many days are deleted; 0 keeps them all.
    audit_retention_days: int = 0
    # Each statute article's effective date (scripts/build_article_dates.py); optional.
    article_dates_path: Path | None = None
    # Which precedent cites which (scripts/build_precedent_citations.py, D-69); optional.
    precedent_citations_path: Path | None = None
    # The model that writes the answer. Empty: chat_model.
    answer_model: str = ""
    # How hard the answer model thinks (Messages API output_config.effort). Not measured
    # against the locked set yet (ROADMAP T-8).
    answer_effort: str = "medium"
    # The model that reads the sources and confirms which answer the question (verify.py).
    # Empty: chat_model.
    verify_model: str = ""
    # Sources the answer model is given besides the confirmed ones (orchestrator.select_sources):
    # with every source (15-50, up to 13k tokens) the answer pulled in unrelated material.
    answer_extra_sources: int = 4
    # Every text model call (llm.py). Empty: ANTHROPIC_API_KEY or an `ant auth` profile.
    anthropic_api_key: str | None = None

    @property
    def answer_model_name(self) -> str:
        return self.answer_model or self.chat_model

    @property
    def verify_model_name(self) -> str:
        return self.verify_model or self.chat_model


def _non_negative_int(name: str) -> int:
    value = int(os.getenv(name, "0") or 0)
    if value < 0:
        raise ValueError(f"{name} must be 0 or more")
    return value


def get_settings() -> Settings:
    threshold = float(os.getenv("TRUST_THRESHOLD", "0.45"))
    if not 0 <= threshold <= 1:
        raise ValueError("TRUST_THRESHOLD must be between 0 and 1")

    legacy = [name for name in LEGACY_MODEL_VARIABLES if os.getenv(name)]
    if legacy:
        logger.warning(
            "%s no longer read: text models are set with %s",
            ", ".join(legacy),
            "TIMELY_CHAT_MODEL, TIMELY_ANSWER_MODEL, TIMELY_VERIFY_MODEL"
            if llm_provider() == "timely"
            else "CHAT_MODEL, ANSWER_MODEL, VERIFY_MODEL (Claude)",
        )
    timely = llm_provider() == "timely"
    if timely:
        # Timely takes official model names, no "company/" prefix (timely.py, 2026-11-18).
        from legal_agentic_rag import timely as timely_models

        chat_model = os.getenv("TIMELY_CHAT_MODEL") or timely_models.DEFAULT_MODEL
        answer_model = os.getenv("TIMELY_ANSWER_MODEL", "")
        verify_model = os.getenv("TIMELY_VERIFY_MODEL", "")
        for name, model in (("TIMELY_CHAT_MODEL", chat_model), ("TIMELY_ANSWER_MODEL", answer_model), ("TIMELY_VERIFY_MODEL", verify_model)):
            if model:
                try:
                    timely_models.route(model)
                except ValueError as error:
                    raise ValueError(f"{name}: {error}") from None
    else:
        chat_model = os.getenv("CHAT_MODEL") or "claude-sonnet-5-5"
        answer_model = os.getenv("ANSWER_MODEL", "")
        verify_model = os.getenv("VERIFY_MODEL", "")
        for name, model in (("CHAT_MODEL", chat_model), ("ANSWER_MODEL", answer_model), ("VERIFY_MODEL", verify_model)):
            if model and not model.startswith("claude-"):
                raise ValueError(f"{name} must be a Claude model (claude-...), got {model!r}")
    answer_effort = os.getenv("ANSWER_EFFORT", "medium") or "medium"
    if answer_effort not in {"low", "medium", "high", "xhigh", "max"}:
        raise ValueError("ANSWER_EFFORT must be low, medium, high, xhigh or max")

    return Settings(
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        chat_model=chat_model,
        embedding_model=os.getenv(
            "OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
        ),
        admin_api_key=os.getenv("ADMIN_API_KEY") or None,
        web_search_enabled=os.getenv("WEB_SEARCH_ENABLED", "false").lower()
        in {"1", "true", "yes"},
        # Reword everyday questions into legal terms before searching (one chat call).
        question_rewrite=os.getenv("QUESTION_REWRITE", "true").lower() in {"1", "true", "yes"},
        # Have a model read the top sources and confirm one answers the question (one chat call).
        verify_sources=os.getenv("VERIFY_SOURCES", "true").lower() in {"1", "true", "yes"},
        trust_threshold=threshold,
        raw_markdown_dir=_project_path("RAW_MARKDOWN_DIR", "data/raw_markdown"),
        processed_dir=_project_path("PROCESSED_DIR", "data/processed"),
        graph_path=_project_path(
            "KNOWLEDGE_GRAPH_PATH", "data/knowledge_graph.sqlite3"
        ),
        chunk_store_path=_project_path(
            "CHUNK_STORE_PATH", "data/processed/chunks.sqlite3"
        ),
        article_dates_path=_project_path("ARTICLE_DATES_PATH", "data/article_dates.sqlite3"),
        precedent_citations_path=_project_path(
            "PRECEDENT_CITATIONS_PATH", "data/precedent_citations.sqlite3"
        ),
        qdrant_url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
        qdrant_collection=os.getenv("QDRANT_COLLECTION", "legal_chunks"),
        qdrant_storage_dir=_project_path("QDRANT_STORAGE_DIR", "data/qdrant"),
        audit_db_path=_project_path("AUDIT_DB_PATH", "data/audit.sqlite3"),
        web_origins=[
            origin.strip()
            for origin in os.getenv("WEB_ORIGINS", "http://localhost:5173").split(",")
            if origin.strip()
        ],
        query_rate_limit=_non_negative_int("QUERY_RATE_LIMIT_PER_MINUTE"),
        audit_retention_days=_non_negative_int("AUDIT_RETENTION_DAYS"),
        answer_model=answer_model,
        answer_effort=answer_effort,
        verify_model=verify_model,
        answer_extra_sources=max(0, int(os.getenv("ANSWER_EXTRA_SOURCES", "4") or 4)),
    )


def with_model(settings: Settings, model: str) -> Settings:
    """The same settings with every text model role (rewording, source check, answer) set
    to one model: evaluation runs that compare models (llm.client_for gives its client)."""
    from dataclasses import replace

    return replace(settings, chat_model=model, answer_model="", verify_model="")
