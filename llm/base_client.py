# llm/base_client.py
# Base LLM client with shared logic for all providers
#
# Extracted from openrouter_client.py to support multiple providers
# (OpenRouter, Nara Router, etc.) with the same retry/fallback/validation.
#
# Subclasses MUST implement:
#   - _get_headers()       → provider-specific auth headers
#   - provider_name (property) → human-readable name for logs

import json
import re
import time
import logging
import sys
from abc import ABC, abstractmethod
from typing import Optional
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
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
# BASE CLIENT
# ============================================================
class BaseLLMClient(ABC):
    """
    Shared LLM client logic for all OpenAI-compatible providers.
    
    Provides:
    - Multi-model fallback chain
    - Truncation detection (auto-switch)
    - JSON error detection (auto-switch)
    - Empty response handling (auto-switch)
    - Retry logic with exponential backoff
    
    Subclasses set: api_key, base_url, models, and implement _get_headers().
    """

    def __init__(self, api_key: str, base_url: str, models: list[str]):
        self.api_key = api_key
        self.base_url = base_url
        self.models = models
        self.max_retries = config.LLM_MAX_RETRIES
        self.retry_delays = config.LLM_RETRY_DELAYS
        self.timeout = config.LLM_REQUEST_TIMEOUT

        self.total_calls = 0
        self.successful_calls = 0
        self.failed_calls = 0
        self.current_model_index = 0

        if not self.api_key:
            raise LLMError(
                f"{self.provider_name} API key not found. "
                f"Please check your .env file."
            )

    # ==================================================================
    # ABSTRACT METHODS — Subclasses MUST implement
    # ==================================================================

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider name for logs."""
        pass

    @abstractmethod
    def _get_headers(self) -> dict:
        """Return provider-specific auth headers."""
        pass

    # ==================================================================
    # SHARED REQUEST LOGIC
    # ==================================================================

    def _build_payload(
        self, model: str, messages: list, max_tokens: int, temperature: float
    ) -> dict:
        return {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

    def _parse_response(
        self, response_data: dict, model: str
    ) -> tuple[str, str]:
        """
        Extract content from OpenAI-compatible response.
        Returns: (content, finish_reason)
        """
        if "error" in response_data:
            error_info = response_data["error"]
            error_msg = (
                error_info.get("message", str(error_info))
                if isinstance(error_info, dict) else str(error_info)
            )
            raise LLMError(f"API error from {model}: {error_msg}")

        choices = response_data.get("choices", [])
        if not choices:
            raise EmptyResponseError(f"Model {model} returned no choices")

        first_choice = choices[0]
        finish_reason = first_choice.get("finish_reason", "unknown")

        content = ""
        message = first_choice.get("message", {}) or {}
        content = message.get("content", "") or ""

        if not content:
            reasoning = message.get("reasoning", "") or ""
            if reasoning:
                logger.info(f"[{model}] Using 'reasoning' field as content")
                content = reasoning

        if not content:
            content = first_choice.get("text", "") or ""

        if not content:
            delta = first_choice.get("delta", {}) or {}
            content = delta.get("content", "") or ""

        if not content:
            raise EmptyResponseError(f"Model {model} returned empty content")

        content = content.strip()
        if not content:
            raise EmptyResponseError(f"Model {model} returned only whitespace")

        return content, finish_reason

    def _is_rate_limited(self, response: httpx.Response) -> bool:
        return response.status_code in [429, 503]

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
        Returns: (success, result_or_error, error_type)
        """
        payload = self._build_payload(model, messages, max_tokens, temperature)

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.base_url,
                    headers=self._get_headers(),
                    json=payload,
                )

            if self._is_rate_limited(response):
                logger.warning(f"Rate limited on model: {model}")
                return False, f"Rate limited (HTTP {response.status_code})", "rate_limit"

            if response.status_code >= 500:
                return False, f"Server error (HTTP {response.status_code})", "error"

            if response.status_code >= 400:
                error_detail = response.text[:300]
                return False, f"Client error (HTTP {response.status_code}): {error_detail}", "error"

            try:
                response_data = response.json()
            except json.JSONDecodeError as e:
                return False, f"Invalid JSON response: {str(e)}", "error"

            try:
                content, finish_reason = self._parse_response(response_data, model)
            except EmptyResponseError as e:
                return False, str(e), "empty"
            except LLMError as e:
                return False, str(e), "error"

            if finish_reason == "length":
                logger.warning(
                    f"[{model}] Response TRUNCATED at max_tokens={max_tokens}"
                )
                return False, f"Response truncated (hit max_tokens={max_tokens})", "truncated"

            if require_valid_json:
                if not self._is_valid_json(content):
                    logger.warning(f"[{model}] Returned invalid JSON")
                    return False, f"Invalid JSON from {model}", "invalid_json"

            return True, content, ""

        except httpx.TimeoutException:
            return False, f"Request timed out after {self.timeout}s", "error"
        except httpx.RequestError as e:
            return False, f"Network error: {str(e)}", "error"

    def _is_valid_json(self, text: str) -> bool:
        """Check if text can be parsed as JSON (with common extraction methods)."""
        try:
            json.loads(text)
            return True
        except json.JSONDecodeError:
            pass

        matches = re.findall(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', text)
        for match in matches:
            try:
                json.loads(match)
                return True
            except json.JSONDecodeError:
                continue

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
        """Get a completion with automatic model fallback."""
        max_tokens = max_tokens or config.LLM_MAX_TOKENS
        temperature = temperature if temperature is not None else config.LLM_TEMPERATURE

        self.total_calls += 1
        logger.info(f"[{task_name}] Starting LLM call #{self.total_calls} ({self.provider_name})")

        last_error = ""

        for model_index, model in enumerate(self.models):
            logger.info(
                f"[{task_name}] [Model {model_index + 1}/{len(self.models)}] "
                f"Trying: {model}"
            )

            for attempt in range(self.max_retries):
                success, result, error_type = self._try_single_request(
                    model, messages, max_tokens, temperature, require_valid_json
                )

                if success:
                    self.successful_calls += 1
                    self.current_model_index = model_index
                    logger.info(
                        f"[{task_name}] Success with {model} "
                        f"(model {model_index + 1}, attempt {attempt + 1})"
                    )
                    return result

                last_error = result
                logger.warning(
                    f"[{task_name}] Attempt {attempt + 1}/{self.max_retries} "
                    f"failed for {model} ({error_type}): {result[:150]}"
                )

                if error_type in ["empty", "rate_limit", "truncated", "invalid_json"]:
                    logger.info(
                        f"[{task_name}] Error type '{error_type}' → switching to next model"
                    )
                    if error_type == "rate_limit":
                        delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)]
                        logger.info(f"[{task_name}] Rate limited — waiting {delay}s before next model...")
                        time.sleep(delay)
                    break

                if attempt < self.max_retries - 1:
                    delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)]
                    logger.info(f"[{task_name}] Waiting {delay}s before retry...")
                    time.sleep(delay)

        self.failed_calls += 1
        raise LLMError(
            f"All {len(self.models)} models failed for task '{task_name}' "
            f"on {self.provider_name}. Last error: {last_error}"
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
        """Get a JSON completion — validates JSON before returning."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        raw_response = self.complete(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            task_name=task_name,
            require_valid_json=True,
        )

        return self._extract_json(raw_response, task_name)

    # ==================================================================
    # JSON EXTRACTION
    # ==================================================================

    def _extract_json(self, text: str, task_name: str = "") -> dict:
        """Extract JSON from LLM response text."""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        matches = re.findall(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', text)
        if matches:
            for match in matches:
                try:
                    return json.loads(match)
                except json.JSONDecodeError:
                    continue

        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass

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
            "provider": self.provider_name,
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "success_rate": (
                f"{(self.successful_calls / self.total_calls * 100):.1f}%"
                if self.total_calls > 0 else "N/A"
            ),
            "current_model": self.models[self.current_model_index] if self.models else "N/A",
        }

    def test_connection(self) -> tuple[bool, str]:
        logger.info(f"Testing {self.provider_name} API connection...")
        try:
            response = self.complete_with_system(
                system_prompt="You are a helpful assistant.",
                user_prompt="Say hello in one word.",
                max_tokens=20,
                temperature=0.0,
                task_name="Connection Test",
            )
            return True, (
                f"Connected to {self.provider_name}! "
                f"Model: {self.models[self.current_model_index]}\n"
                f"Response: {response}"
            )
        except LLMError as e:
            return False, f"Connection failed ({self.provider_name}): {str(e)}"
