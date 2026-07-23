# llm/nara_router_client.py
# Nara Router API client — thin wrapper around BaseLLMClient
#
# Nara Router is an OpenAI-compatible gateway at https://router.bynara.id/v1
# Docs: https://router.bynara.id/docs
#
# Inherits all shared logic (retry, fallback, JSON validation, truncation detection).
# Only sets Nara Router-specific: API key, base URL, models, headers.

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


class NaraRouterClient(BaseLLMClient):
    """
    Nara Router API client with multi-model fallback chain.
    
    All shared logic lives in BaseLLMClient.
    This class only provides Nara-specific config:
    - Base URL: https://router.bynara.id/v1/chat/completions
    - Auth: Bearer token (sk-nry-...)
    - Models: nemotron-3-ultra, laguna-s-2.1, glm-5.2-free, etc.
    """

    def __init__(self):
        super().__init__(
            api_key=config.NARA_API_KEY,
            base_url=config.NARA_BASE_URL,
            models=config.NARA_MODELS,
        )

    @property
    def provider_name(self) -> str:
        return "NaraRouter"

    def _get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }


# ============================================================
# SINGLETON
# ============================================================
_client_instance: Optional[NaraRouterClient] = None


def get_nara_client() -> NaraRouterClient:
    global _client_instance
    if _client_instance is None:
        _client_instance = NaraRouterClient()
    return _client_instance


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
    print("   NARA ROUTER CLIENT - CONNECTION TEST")
    print("=" * 60)

    try:
        client = NaraRouterClient()

        print(f"\nConfiguration:")
        print(f"   Provider     : {client.provider_name}")
        print(f"   Base URL     : {client.base_url}")
        print(f"   Total models : {len(client.models)}")
        print(f"   Models       : {', '.join(client.models)}")
        print(f"   Timeout      : {config.LLM_REQUEST_TIMEOUT}s")
        masked_key = f"{config.NARA_API_KEY[:12]}...{config.NARA_API_KEY[-4:]}" if len(config.NARA_API_KEY) > 16 else "***set***"
        print(f"   API Key      : {masked_key}")

        print(f"\nTesting connection...")
        success, message = client.test_connection()
        print(f"\n{message}")

        if success:
            print(f"\nUsage Stats:")
            for key, value in client.get_usage_stats().items():
                print(f"   {key}: {value}")
            print(f"\nNara Router client is ready!")
        else:
            print(f"\nPlease check your API key and try again.")
            sys.exit(1)

    except LLMError as e:
        print(f"\nSetup Error: {e}")
        sys.exit(1)

    print("\n" + "=" * 60 + "\n")
