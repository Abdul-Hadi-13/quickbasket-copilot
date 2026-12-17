"""Configuration and model factory for QuickBasket Support Copilot."""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter


class ConfigError(RuntimeError):
    """Raised when required environment configuration is missing or invalid."""


def store_today() -> str:
    """Return the configured store date string (e.g. '2026-12-21')."""
    load_dotenv()
    today = os.getenv("STORE_TODAY", "2026-12-21").strip()
    return today or "2026-12-21"


def get_model() -> BaseChatModel:
    """Create and return the configured chat model with retries and rate limiting."""
    load_dotenv()

    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "GOOGLE_API_KEY is missing. Copy .env.example to .env and add your Gemini API key."
        )

    model_name = os.getenv("MODEL", "").strip()
    if not model_name:
        raise ConfigError(
            "MODEL is missing. Set MODEL in .env (for example: google_genai:gemini-3.1-flash-lite)."
        )

    rpm_raw = os.getenv("REQUESTS_PER_MINUTE", "6").strip()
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

    # Do not set temperature so Gemini 3 models keep their default (1.0).
    return init_chat_model(
        model_name,
        rate_limiter=rate_limiter,
        max_retries=3,
    )


def main() -> None:
    """Run a single real model check and print the reply."""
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
