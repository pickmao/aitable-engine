from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def _token_count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _token_details(value: Any) -> dict[str, int]:
    if not isinstance(value, Mapping):
        return {}
    return {
        str(key): _token_count(count)
        for key, count in value.items()
        if _token_count(count) > 0
    }


def empty_agent_usage() -> dict[str, Any]:
    return {
        "inputTokens": 0,
        "cachedInputTokens": 0,
        "outputTokens": 0,
        "reasoningOutputTokens": 0,
        "totalTokens": 0,
        "models": {},
    }


def normalize_usage_metadata(
    usage_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Normalize LangChain's per-model usage into one request-level summary."""

    result = empty_agent_usage()
    if not isinstance(usage_metadata, Mapping):
        return result

    models: dict[str, dict[str, Any]] = {}
    for model_name, raw_usage in sorted(
        usage_metadata.items(), key=lambda item: str(item[0])
    ):
        if not isinstance(raw_usage, Mapping):
            continue
        input_tokens = _token_count(raw_usage.get("input_tokens"))
        output_tokens = _token_count(raw_usage.get("output_tokens"))
        total_tokens = _token_count(raw_usage.get("total_tokens"))
        if total_tokens == 0:
            total_tokens = input_tokens + output_tokens
        input_details = _token_details(raw_usage.get("input_token_details"))
        output_details = _token_details(raw_usage.get("output_token_details"))
        cached_input_tokens = _token_count(
            input_details.get("cache_read") or input_details.get("cached_tokens")
        )
        reasoning_output_tokens = _token_count(output_details.get("reasoning"))
        normalized_model = {
            "inputTokens": input_tokens,
            "cachedInputTokens": min(cached_input_tokens, input_tokens),
            "outputTokens": output_tokens,
            "reasoningOutputTokens": min(reasoning_output_tokens, output_tokens),
            "totalTokens": total_tokens,
            "inputTokenDetails": input_details,
            "outputTokenDetails": output_details,
        }
        models[str(model_name)] = normalized_model
        result["inputTokens"] += normalized_model["inputTokens"]
        result["cachedInputTokens"] += normalized_model["cachedInputTokens"]
        result["outputTokens"] += normalized_model["outputTokens"]
        result["reasoningOutputTokens"] += normalized_model[
            "reasoningOutputTokens"
        ]
        result["totalTokens"] += normalized_model["totalTokens"]

    result["models"] = models
    return result
