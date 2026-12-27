"""Configuration and model factory for QuickBasket Support Copilot."""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pinecone import Pinecone


class ConfigError(RuntimeError):
    """Raised when required environment configuration is missing or invalid."""


def store_today() -> str:
    """Return the configured store date string (e.g. '2026-12-21')."""
    load_dotenv()
    today = os.getenv("STORE_TODAY", "2026-12-21").strip()
    return today or "2026-12-21"


def configure_tracing() -> bool:
    """Enable LangSmith tracing only when opted in via backend env (B5).

    Requires both LANGSMITH_TRACING=true and a non-empty LANGSMITH_API_KEY.
    Never prints or logs the key. Returns True when tracing is enabled.
    """
    load_dotenv()
    enabled = os.getenv("LANGSMITH_TRACING", "").strip().lower() in ("1", "true", "yes", "on")
    key = os.getenv("LANGSMITH_API_KEY", "").strip()
    if not enabled or not key:
        os.environ.pop("LANGCHAIN_TRACING_V2", None)
        return False
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    project = os.getenv("LANGSMITH_PROJECT", "").strip()
    if project:
        os.environ["LANGCHAIN_PROJECT"] = project
    return True


def get_model() -> BaseChatModel:
    """Create and return the configured chat model with retries and rate limiting."""
    load_dotenv()
    configure_tracing()

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "GROQ_API_KEY is missing. Copy .env.example to .env and add your Groq API key."
        )

    model_name = os.getenv("MODEL", "").strip()
    if not model_name:
        raise ConfigError(
            "MODEL is missing. Set MODEL in .env (for example: groq:llama-3.3-70b-versatile)."
        )

    rpm_raw = os.getenv("REQUESTS_PER_MINUTE", "30").strip()
    try:
        rpm = float(rpm_raw)
        if rpm <= 0:
            raise ValueError
    except ValueError as exc:
        raise ConfigError(
            f"REQUESTS_PER_MINUTE must be a positive number, got {rpm_raw!r}."
        ) from exc

    rate_limiter = InMemoryRateLimiter(
        requests_per_second=rpm / 60.0,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )

    return init_chat_model(
        model_name,
        api_key=api_key,
        rate_limiter=rate_limiter,
        max_retries=3,
    )


def get_embeddings() -> Embeddings:
    """Create the configured Gemini embedding model (no task_type override)."""
    load_dotenv()

    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "GOOGLE_API_KEY is missing. Add your Gemini key to .env to use embeddings."
        )

    model_name = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001").strip()
    if not model_name:
        model_name = "gemini-embedding-001"

    dim_raw = os.getenv("EMBEDDING_DIM", "768").strip()
    try:
        dim = int(dim_raw)
        if dim <= 0:
            raise ValueError
    except ValueError as exc:
        raise ConfigError(f"EMBEDDING_DIM must be a positive integer, got {dim_raw!r}.") from exc

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        output_dimensionality=dim,
        google_api_key=api_key,
    )


def get_vector_client() -> Pinecone:
    """Create a Pinecone client for the configured index."""
    load_dotenv()

    api_key = os.getenv("PINECONE_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "PINECONE_API_KEY is missing. Add your Pinecone API key to .env."
        )

    return Pinecone(api_key=api_key)


def _pinecone_index_name() -> str:
    """Return the configured Pinecone index name."""
    load_dotenv()
    return os.getenv("PINECONE_INDEX", "quickbasket_help").strip() or "quickbasket_help"


def _check_rag() -> None:
    """Check embedding size and Pinecone reachability and print the setup result."""
    try:
        embeddings = get_embeddings()
        client = get_vector_client()
        vector = embeddings.embed_query("QuickBasket setup check")
        client.describe_index(_pinecone_index_name())
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        print(f"Embeddings/Pinecone check failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"Embedding length: {len(vector)}")
    print("Pinecone OK")


def main() -> None:
    """Run a single real model check, or the RAG check with the `rag` argument."""
    if len(sys.argv) > 1 and sys.argv[1] == "rag":
        _check_rag()
        return

    try:
        model = get_model()
        response = model.invoke("Say hello from QuickBasket in one short sentence.")
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        print(f"Model call failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print(response.content)


if __name__ == "__main__":
    main()
