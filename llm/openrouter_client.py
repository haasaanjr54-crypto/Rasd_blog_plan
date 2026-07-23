# llm/openrouter_client.py
# OpenRouter API client — thin wrapper around BaseLLMClient
#
# Inherits all shared logic (retry, fallback, JSON validation, truncation detection).
# Only sets OpenRouter-specific: API key, base URL, models, headers.

import logging
import sys
from typing import Optional
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv  # type: ignore
load_dotenv(override=True)

import config
from llm.base_client import BaseLLMClient, LLMError, RateLimitError

logger = logging.getLogger(__name__)


class OpenRouterClient(BaseLLMClient):
    """
    OpenRouter API client with multi-model fallback chain.
    All shared logic lives in BaseLLMClient.
    """

    def __init__(self):
        super().__init__(
            api_key=config.OPENROUTER_API_KEY,
            base_url=config.OPENROUTER_CHAT_ENDPOINT,
            models=config.ALL_MODELS,
        )

    @property
    def provider_name(self) -> str:
        return "OpenRouter"

    def _get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": config.SITE_URL,
            "X-Title": config.SITE_NAME,
        }


# ============================================================
# SINGLETON
# ============================================================
_client_instance: Optional[OpenRouterClient] = None


def get_openrouter_client() -> OpenRouterClient:
    global _client_instance
    if _client_instance is None:
        _client_instance = OpenRouterClient()
    return _client_instance


# Keep backward-compatible alias
def get_llm_client() -> OpenRouterClient:
    return get_openrouter_client()


# ============================================================
# TEST
# ============================================================
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format=config.LOG_FORMAT,
        datefmt=config.LOG_DATE_FORMAT,
    )

    print("\n" + "=" * 60)
    print("   OPENROUTER CLIENT - CONNECTION TEST")
    print("=" * 60)

    try:
        client = OpenRouterClient()

        print(f"\nConfiguration:")
        print(f"   Provider     : {client.provider_name}")
        print(f"   Total models : {len(client.models)}")
        print(f"   Primary      : {config.PRIMARY_MODEL}")
        print(f"   Fallbacks    : {len(config.FALLBACK_MODELS)}")
        print(f"   Timeout      : {config.LLM_REQUEST_TIMEOUT}s")
        print(f"   API Key      : {config.OPENROUTER_API_KEY[:12]}...{config.OPENROUTER_API_KEY[-4:]}")

        print(f"\nModel fallback chain:")
        for i, m in enumerate(client.models, 1):
            marker = "PRIMARY " if i == 1 else "FALLBACK"
            print(f"   {i}. [{marker}] {m}")

        print(f"\nTesting connection...")
        success, message = client.test_connection()
        print(f"\n{message}")

        if success:
            print(f"\nUsage Stats:")
            for key, value in client.get_usage_stats().items():
                print(f"   {key}: {value}")
            print(f"\nOpenRouter client is ready!")
        else:
            print(f"\nPlease check your API key and try again.")
            sys.exit(1)

    except LLMError as e:
        print(f"\nSetup Error: {e}")
        sys.exit(1)

    print("\n" + "=" * 60 + "\n")
