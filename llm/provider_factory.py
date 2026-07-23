# llm/provider_factory.py
# Unified LLM client factory — supports single provider or cross-provider model chain
#
# Usage:
#   from llm.provider_factory import get_llm_client
#   client = get_llm_client()
#
# Modes (set LLM_PROVIDER in .env):
#   "openrouter" — Use OpenRouter only (default, backward-compatible)
#   "nara"       — Use Nara Router only
#   "chain"      — Mixed model chain across providers (set MODEL_CHAIN in .env)
#
# MODEL_CHAIN format (when LLM_PROVIDER=chain):
#   "nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free, nara/laguna-s-2.1"
#
# Each entry: "provider/model_name" — the client routes to the right provider.

import logging
import sys
from typing import Optional
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv  # type: ignore
load_dotenv(override=True)

import config
from llm.base_client import BaseLLMClient, LLMError

logger = logging.getLogger(__name__)


# ============================================================
# CHAIN CLIENT — Cross-provider fallback chain
# ============================================================
class ChainClient(BaseLLMClient):
    """
    Wraps multiple provider clients into a single fallback chain.
    
    Each model entry is prefixed with its provider: "provider/model".
    When complete() is called, it tries each model in order, routing
    to the correct provider's API endpoint.
    
    Example chain: "nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free"
    """

    def __init__(self, chain_entries: list[dict]):
        """
        Args:
            chain_entries: List of {"provider": "nara"|"openrouter", "model": "model-name"}
        """
        self.chain_entries = chain_entries
        self._clients = {}
        self._model_to_provider = {}

        # Build provider clients on demand
        provider_configs = {
            "openrouter": {
                "api_key": config.OPENROUTER_API_KEY,
                "base_url": config.OPENROUTER_CHAT_ENDPOINT,
            },
            "nara": {
                "api_key": config.NARA_API_KEY,
                "base_url": config.NARA_BASE_URL,
            },
        }

        # Validate that required keys exist
        for entry in chain_entries:
            provider = entry["provider"]
            if provider not in provider_configs:
                raise LLMError(f"Unknown provider in chain: {provider}")
            if not provider_configs[provider]["api_key"]:
                raise LLMError(
                    f"API key for {provider} not found in .env. "
                    f"Required for chain mode."
                )

        # Build model list (just model names) and provider mapping
        models = [e["model"] for e in chain_entries]
        self._model_to_provider = {e["model"]: e["provider"] for e in chain_entries}
        self._provider_configs = provider_configs

        # Init base with dummy values (we override complete() behavior)
        super().__init__(
            api_key=chain_entries[0]["provider"],  # dummy
            base_url="chain",
            models=models,
        )

    @property
    def provider_name(self) -> str:
        providers = sorted(set(e["provider"] for e in self.chain_entries))
        return f"Chain({'+'.join(providers)})"

    def _get_headers(self) -> dict:
        return {}  # Not used — each sub-client handles its own headers

    def _get_client_for_model(self, model: str) -> BaseLLMClient:
        """Get or create the provider client for a given model."""
        provider = self._model_to_provider.get(model)
        if not provider:
            raise LLMError(f"No provider mapped for model: {model}")

        if provider not in self._clients:
            if provider == "openrouter":
                from llm.openrouter_client import OpenRouterClient
                self._clients[provider] = OpenRouterClient()
            elif provider == "nara":
                from llm.nara_router_client import NaraRouterClient
                self._clients[provider] = NaraRouterClient()

        return self._clients[provider]

    def complete(
        self,
        messages: list,
        max_tokens=None,
        temperature=None,
        task_name: str = "LLM Task",
        require_valid_json: bool = False,
    ) -> str:
        """
        Try each model in the chain, routing to the correct provider.
        Falls back to next model/provider on failure.
        """
        max_tokens = max_tokens or config.LLM_MAX_TOKENS
        temperature = temperature if temperature is not None else config.LLM_TEMPERATURE

        self.total_calls += 1
        logger.info(
            f"[{task_name}] Starting chain call #{self.total_calls} "
            f"({len(self.models)} models across providers)"
        )

        last_error = ""

        for model_index, model in enumerate(self.models):
            provider = self._model_to_provider[model]
            client = self._get_client_for_model(model)

            logger.info(
                f"[{task_name}] [Model {model_index + 1}/{len(self.models)}] "
                f"Trying: {provider}/{model}"
            )

            # Use the sub-client's retry logic directly
            for attempt in range(self.max_retries):
                success, result, error_type = client._try_single_request(
                    model, messages, max_tokens, temperature, require_valid_json
                )

                if success:
                    self.successful_calls += 1
                    self.current_model_index = model_index
                    logger.info(
                        f"[{task_name}] Success with {provider}/{model} "
                        f"(model {model_index + 1}, attempt {attempt + 1})"
                    )
                    return result

                last_error = result
                logger.warning(
                    f"[{task_name}] Attempt {attempt + 1}/{self.max_retries} "
                    f"failed for {provider}/{model} ({error_type}): {result[:150]}"
                )

                if error_type in ["empty", "rate_limit", "truncated", "invalid_json"]:
                    logger.info(
                        f"[{task_name}] Error '{error_type}' → next model"
                    )
                    break

                if attempt < self.max_retries - 1:
                    from llm.base_client import BaseLLMClient as _Base
                    delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)]
                    logger.info(f"[{task_name}] Waiting {delay}s before retry...")
                    import time
                    time.sleep(delay)

        self.failed_calls += 1
        raise LLMError(
            f"All {len(self.models)} models in chain failed for task '{task_name}'. "
            f"Last error: {last_error}"
        )


# ============================================================
# FACTORY
# ============================================================
_client_instance: Optional[BaseLLMClient] = None


def get_llm_client() -> BaseLLMClient:
    """
    Get the LLM client based on LLM_PROVIDER config.
    
    Modes:
    - "openrouter" → OpenRouterClient (backward-compatible default)
    - "nara"       → NaraRouterClient
    - "chain"      → ChainClient with mixed providers from MODEL_CHAIN
    """
    global _client_instance
    if _client_instance is not None:
        return _client_instance

    provider = config.LLM_PROVIDER

    if provider == "nara":
        from llm.nara_router_client import NaraRouterClient
        _client_instance = NaraRouterClient()
        logger.info(f"[factory] Using Nara Router client")

    elif provider == "chain":
        chain_entries = _parse_model_chain(config.MODEL_CHAIN)
        _client_instance = ChainClient(chain_entries)
        logger.info(
            f"[factory] Using chain client with {len(chain_entries)} models"
        )

    else:
        # Default: OpenRouter (backward-compatible)
        from llm.openrouter_client import OpenRouterClient
        _client_instance = OpenRouterClient()
        logger.info(f"[factory] Using OpenRouter client")

    return _client_instance


def _parse_model_chain(chain_str: str) -> list[dict]:
    """
    Parse MODEL_CHAIN string into chain entries.
    
    Format: "provider/model, provider/model, ..."
    Example: "nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free"
    
    Returns: [{"provider": "nara", "model": "nemotron-3-ultra"}, ...]
    """
    if not chain_str or not chain_str.strip():
        raise LLMError(
            "MODEL_CHAIN is empty. Set it in .env when LLM_PROVIDER=chain.\n"
            'Example: MODEL_CHAIN=nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free'
        )

    entries = []
    for part in chain_str.split(","):
        part = part.strip()
        if not part:
            continue

        if "/" not in part:
            raise LLMError(
                f"Invalid chain entry: '{part}'. "
                f"Format must be 'provider/model' (e.g., 'nara/nemotron-3-ultra')"
            )

        # Split on first "/" only (model names can contain slashes)
        provider, model = part.split("/", 1)
        provider = provider.strip().lower()
        model = model.strip()

        if provider not in ("openrouter", "nara"):
            raise LLMError(
                f"Unknown provider '{provider}' in chain entry '{part}'. "
                f"Valid providers: openrouter, nara"
            )

        entries.append({"provider": provider, "model": model})

    if not entries:
        raise LLMError("MODEL_CHAIN parsed to empty list. Check your .env config.")

    return entries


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
    print("   LLM PROVIDER FACTORY — TEST")
    print("=" * 60)

    print(f"\nConfig:")
    print(f"   LLM_PROVIDER: {config.LLM_PROVIDER}")
    if config.LLM_PROVIDER == "chain":
        print(f"   MODEL_CHAIN : {config.MODEL_CHAIN}")

    try:
        client = get_llm_client()

        print(f"\nClient Info:")
        print(f"   Provider    : {client.provider_name}")
        print(f"   Models      : {', '.join(client.models)}")

        print(f"\nTesting connection...")
        success, message = client.test_connection()
        print(f"\n{message}")

        if success:
            print(f"\nUsage Stats:")
            for key, value in client.get_usage_stats().items():
                print(f"   {key}: {value}")
            print(f"\nLLM client is ready!")
        else:
            print(f"\nConnection failed. Check your API key(s).")
            sys.exit(1)

    except LLMError as e:
        print(f"\nError: {e}")
        sys.exit(1)

    print("\n" + "=" * 60 + "\n")
