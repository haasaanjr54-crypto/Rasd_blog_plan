# llm/openrouter_client.py
# OpenRouter API client with SMART fallback logic
#
# Key improvements:
# - TRUNCATION detection → auto-switch to next model
# - JSON errors → auto-retry with next model
# - Complete finish_reason handling
# - Better logging so we can see what's happening

import json
import time
import logging
import sys
from typing import Optional
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv  # type: ignore
load_dotenv(override=True)

import config

logger = logging.getLogger(__name__)


# ============================================================
# EXCEPTIONS
# ============================================================
class LLMError(Exception):
    """General LLM error."""
    pass


class RateLimitError(LLMError):
    """Rate limit hit — should try next model or wait."""
    pass


class EmptyResponseError(LLMError):
    """Model returned an empty response — try next model."""
    pass


class TruncatedResponseError(LLMError):
    """Model response was cut off (hit max_tokens) — try next model."""
    pass


class InvalidJSONError(LLMError):
    """Model returned invalid JSON — try next model."""
    pass


# ============================================================
# CLIENT
# ============================================================
class OpenRouterClient:
    """
    OpenRouter API client with:
    - Multi-model fallback chain
    - Truncation detection (auto-switch)
    - JSON error detection (auto-switch)
    - Empty response handling (auto-switch)
    - Retry logic with exponential backoff
    """

    def __init__(self):
        self.api_key = config.OPENROUTER_API_KEY
        self.base_url = config.OPENROUTER_CHAT_ENDPOINT
        self.models = config.ALL_MODELS
        self.max_retries = config.LLM_MAX_RETRIES
        self.retry_delays = config.LLM_RETRY_DELAYS
        self.timeout = config.LLM_REQUEST_TIMEOUT

        self.total_calls = 0
        self.successful_calls = 0
        self.failed_calls = 0
        self.current_model_index = 0

        if not self.api_key:
            raise LLMError(
                "OpenRouter API key not found. "
                "Please set OPENROUTER_API_KEY in your .env file."
            )

    # ==================================================================
    # REQUEST BUILDING
    # ==================================================================
    def _get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": config.SITE_URL,
            "X-Title": config.SITE_NAME,
        }

    def _build_payload(
        self, model: str, messages: list, max_tokens: int, temperature: float
    ) -> dict:
        return {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

    # ==================================================================
    # RESPONSE PARSING (with truncation detection!)
    # ==================================================================
    def _parse_response(
        self, response_data: dict, model: str
    ) -> tuple[str, str]:
        """
        Extract content from API response.
        
        Returns:
            (content, finish_reason)
            finish_reason: "stop" (complete), "length" (truncated), etc.
        
        Raises:
            LLMError if response is invalid
            EmptyResponseError if empty
        """
        # Check for API-level errors
        if "error" in response_data:
            error_info = response_data["error"]
            error_msg = (
                error_info.get("message", str(error_info))
                if isinstance(error_info, dict) else str(error_info)
            )
            raise LLMError(f"API error from {model}: {error_msg}")

        choices = response_data.get("choices", [])

        # Empty choices — model returned nothing
        if not choices:
            logger.warning(
                f"[{model}] Empty choices in response. "
                f"Response keys: {list(response_data.keys())}"
            )
            raise EmptyResponseError(f"Model {model} returned no choices")

        first_choice = choices[0]
        finish_reason = first_choice.get("finish_reason", "unknown")

        # Try to extract content from multiple possible locations
        content = ""
        message = first_choice.get("message", {}) or {}

        # Location 1: Standard "message.content"
        content = message.get("content", "") or ""

        # Location 2: Some models use "reasoning" field (nvidia nemotron)
        if not content:
            reasoning = message.get("reasoning", "") or ""
            if reasoning:
                logger.info(
                    f"[{model}] Using 'reasoning' field as content"
                )
                content = reasoning

        # Location 3: Older "text" format
        if not content:
            content = first_choice.get("text", "") or ""

        # Location 4: Streaming "delta" format
        if not content:
            delta = first_choice.get("delta", {}) or {}
            content = delta.get("content", "") or ""

        if not content:
            logger.warning(
                f"[{model}] No content found. "
                f"Choice keys: {list(first_choice.keys())}, "
                f"Finish reason: {finish_reason}"
            )
            raise EmptyResponseError(f"Model {model} returned empty content")

        content = content.strip()
        if not content:
            raise EmptyResponseError(f"Model {model} returned only whitespace")

        return content, finish_reason

    def _is_rate_limited(self, response: httpx.Response) -> bool:
        return response.status_code in [429, 503]

    # ==================================================================
    # SINGLE REQUEST ATTEMPT
    # ==================================================================
    def _try_single_request(
        self,
        model: str,
        messages: list,
        max_tokens: int,
        temperature: float,
        require_valid_json: bool = False,
    ) -> tuple[bool, str, str]:
        """
        Try one API request.
        
        Args:
            require_valid_json: If True, validate content is valid JSON.
                                If not, treat as failure (switch to next model)
        
        Returns:
            (success, result_or_error, error_type)
            error_type: "rate_limit" | "empty" | "truncated" | "invalid_json" | "error" | ""
        """
        payload = self._build_payload(model, messages, max_tokens, temperature)

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.base_url,
                    headers=self._get_headers(),
                    json=payload,
                )

            # Rate limited
            if self._is_rate_limited(response):
                logger.warning(f"Rate limited on model: {model}")
                return False, f"Rate limited (HTTP {response.status_code})", "rate_limit"

            # Server errors
            if response.status_code >= 500:
                return False, f"Server error (HTTP {response.status_code})", "error"

            # Client errors (bad request, auth, etc.)
            if response.status_code >= 400:
                error_detail = response.text[:300]
                return False, f"Client error (HTTP {response.status_code}): {error_detail}", "error"

            # Parse response body
            try:
                response_data = response.json()
            except json.JSONDecodeError as e:
                return False, f"Invalid JSON response: {str(e)}", "error"

            # Extract content
            try:
                content, finish_reason = self._parse_response(response_data, model)
            except EmptyResponseError as e:
                return False, str(e), "empty"
            except LLMError as e:
                return False, str(e), "error"

            # 🔥 CRITICAL: Detect truncation!
            if finish_reason == "length":
                logger.warning(
                    f"[{model}] ⚠️  Response TRUNCATED at max_tokens={max_tokens} "
                    f"— will try next model"
                )
                return False, f"Response truncated (hit max_tokens={max_tokens})", "truncated"

            # If JSON is required, validate it right here
            if require_valid_json:
                if not self._is_valid_json(content):
                    logger.warning(
                        f"[{model}] ⚠️  Returned invalid JSON — will try next model"
                    )
                    return False, f"Invalid JSON from {model}", "invalid_json"

            return True, content, ""

        except httpx.TimeoutException:
            return False, f"Request timed out after {self.timeout}s", "error"
        except httpx.RequestError as e:
            return False, f"Network error: {str(e)}", "error"

    def _is_valid_json(self, text: str) -> bool:
        """Check if text can be parsed as JSON (with common extraction methods)."""
        # Try direct parse
        try:
            json.loads(text)
            return True
        except json.JSONDecodeError:
            pass

        # Try extracting from markdown block
        import re
        matches = re.findall(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', text)
        for match in matches:
            try:
                json.loads(match)
                return True
            except json.JSONDecodeError:
                continue

        # Try finding { ... }
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1 and end > start:
            try:
                json.loads(text[start:end + 1])
                return True
            except json.JSONDecodeError:
                pass

        return False

    # ==================================================================
    # MAIN ENTRY POINT
    # ==================================================================
    def complete(
        self,
        messages: list,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        task_name: str = "LLM Task",
        require_valid_json: bool = False,
    ) -> str:
        """
        Get a completion with automatic model fallback.
        
        Auto-switches to next model on:
        - Rate limits
        - Empty responses
        - TRUNCATED responses (hit max_tokens)
        - Invalid JSON (if require_valid_json=True)
        - Server errors
        """
        max_tokens = max_tokens or config.LLM_MAX_TOKENS
        temperature = temperature if temperature is not None else config.LLM_TEMPERATURE

        self.total_calls += 1
        logger.info(f"[{task_name}] Starting LLM call #{self.total_calls}")

        last_error = ""

        # Try each model in the fallback chain
        for model_index, model in enumerate(self.models):
            logger.info(
                f"[{task_name}] [Model {model_index + 1}/{len(self.models)}] "
                f"Trying: {model}"
            )

            # Retry logic per model
            for attempt in range(self.max_retries):
                success, result, error_type = self._try_single_request(
                    model, messages, max_tokens, temperature, require_valid_json
                )

                if success:
                    self.successful_calls += 1
                    self.current_model_index = model_index
                    logger.info(
                        f"[{task_name}] ✓ Success with {model} "
                        f"(model {model_index + 1}, attempt {attempt + 1})"
                    )
                    return result

                last_error = result
                logger.warning(
                    f"[{task_name}] Attempt {attempt + 1}/{self.max_retries} "
                    f"failed for {model} ({error_type}): {result[:150]}"
                )

                # These error types = switch model immediately (no retry same model)
                if error_type in ["empty", "rate_limit", "truncated", "invalid_json"]:
                    logger.info(
                        f"[{task_name}] Error type '{error_type}' → "
                        f"switching to next model"
                    )
                    break

                # For other errors (network, timeout), retry same model with backoff
                if attempt < self.max_retries - 1:
                    delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)]
                    logger.info(f"[{task_name}] Waiting {delay}s before retry...")
                    time.sleep(delay)

        # All models failed
        self.failed_calls += 1
        raise LLMError(
            f"All {len(self.models)} models failed for task '{task_name}'. "
            f"Last error: {last_error}"
        )

    # ==================================================================
    # CONVENIENCE WRAPPERS
    # ==================================================================
    def complete_with_system(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        task_name: str = "LLM Task",
    ) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        return self.complete(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            task_name=task_name,
        )

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        task_name: str = "LLM JSON Task",
    ) -> dict:
        """
        Get a JSON completion — validates JSON before returning.
        If a model returns invalid/truncated JSON, tries next model.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        
        # Ask complete() to validate JSON — will switch models on invalid JSON
        raw_response = self.complete(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            task_name=task_name,
            require_valid_json=True,   # 🔥 KEY: switch models if JSON bad
        )
        
        return self._extract_json(raw_response, task_name)

    # ==================================================================
    # JSON EXTRACTION
    # ==================================================================
    def _extract_json(self, text: str, task_name: str = "") -> dict:
        """Extract JSON from LLM response text."""
        # Attempt 1: Direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Attempt 2: Extract from markdown code block
        import re
        matches = re.findall(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', text)
        if matches:
            for match in matches:
                try:
                    return json.loads(match)
                except json.JSONDecodeError:
                    continue

        # Attempt 3: Find first { ... last }
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass

        # All attempts failed — log and raise
        logger.error(f"[{task_name}] Failed to parse JSON. Response preview:")
        logger.error(text[:500])
        raise LLMError(
            f"Could not parse JSON from LLM response for task '{task_name}'. "
            f"Response preview: {text[:300]}"
        )

    # ==================================================================
    # STATS / HEALTH
    # ==================================================================
    def get_usage_stats(self) -> dict:
        return {
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "success_rate": (
                f"{(self.successful_calls / self.total_calls * 100):.1f}%"
                if self.total_calls > 0 else "N/A"
            ),
            "current_model": self.models[self.current_model_index],
        }

    def test_connection(self) -> tuple[bool, str]:
        logger.info("Testing OpenRouter API connection...")
        try:
            response = self.complete_with_system(
                system_prompt="You are a helpful assistant.",
                user_prompt="Say hello in one word.",
                max_tokens=20,
                temperature=0.0,
                task_name="Connection Test",
            )
            return True, (
                f"Connected! Model: {self.models[self.current_model_index]}\n"
                f"Response: {response}"
            )
        except LLMError as e:
            return False, f"Connection failed: {str(e)}"


# ============================================================
# SINGLETON
# ============================================================
_client_instance: Optional[OpenRouterClient] = None


def get_llm_client() -> OpenRouterClient:
    global _client_instance
    if _client_instance is None:
        _client_instance = OpenRouterClient()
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
    print("   OPENROUTER CLIENT - CONNECTION TEST")
    print("=" * 60)

    try:
        client = OpenRouterClient()

        print(f"\nConfiguration:")
        print(f"   Total models  : {len(client.models)}")
        print(f"   Primary       : {config.PRIMARY_MODEL}")
        print(f"   Fallbacks     : {len(config.FALLBACK_MODELS)}")
        print(f"   Timeout       : {config.LLM_REQUEST_TIMEOUT}s")
        print(f"   API Key       : {config.OPENROUTER_API_KEY[:12]}...{config.OPENROUTER_API_KEY[-4:]}")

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