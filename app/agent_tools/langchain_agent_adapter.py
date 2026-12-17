from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv

from .agent_model_circuit_breaker import (
    AgentModelUnavailableError,
    agent_model_circuit_key,
    before_agent_model_call,
    classify_agent_model_failure,
    get_agent_model_circuit_state,
    record_agent_model_failure,
    record_agent_model_success,
    release_agent_model_probe,
)
from .table_skill_agent import TableSkillAgentRunner

load_dotenv(override=False)


AgentProvider = Literal["qwen", "glm_code", "openai", "openai_compatible"]

DEFAULT_QWEN_MODEL = "qwen3.8-max"
DEFAULT_QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_GLM_CODE_MODEL = "glm-4.5"
DEFAULT_GLM_CODE_BASE_URL = "https://open.bigmodel.cn/api/coding/paas/v4"


@dataclass(slots=True)
class LangChainAgentConfig:
    """Runtime config for a tool-calling LangChain chat agent."""

    provider: AgentProvider = "qwen"
    model: str = DEFAULT_QWEN_MODEL
    api_key: str = ""
    base_url: str | None = None
    temperature: float = 0.0
    timeout_seconds: float = 60.0
    max_retries: int = 2
    circuit_failure_threshold: int = 2
    circuit_cooldown_seconds: float = 30.0
    system_prompt: str | None = None

    @classmethod
    def from_env(cls, *, prefix: str = "QWEN_") -> "LangChainAgentConfig":
        legacy_prefix = "TABLE_AGENT_"
        is_legacy_glm_prefix = prefix.upper() == "GLM_CODE_"
        default_provider = "glm_code" if is_legacy_glm_prefix else "qwen"
        default_model = (
            DEFAULT_GLM_CODE_MODEL if is_legacy_glm_prefix else DEFAULT_QWEN_MODEL
        )
        default_base_url = (
            DEFAULT_GLM_CODE_BASE_URL
            if is_legacy_glm_prefix
            else DEFAULT_QWEN_BASE_URL
        )

        def primary_env_value(name: str) -> str:
            value = os.getenv(f"{prefix}{name}")
            return value.strip() if value is not None else ""

        def legacy_env_value(name: str) -> str:
            value = os.getenv(f"{legacy_prefix}{name}")
            return value.strip() if value is not None else ""

        def env_value(name: str, default: str = "") -> str:
            primary = primary_env_value(name)
            if primary:
                return primary
            legacy = legacy_env_value(name)
            if legacy:
                return legacy
            return default

        provider = env_value("PROVIDER", default_provider)
        model = env_value("MODEL", default_model)
        api_key = primary_env_value("KEY") or primary_env_value("API_KEY")
        if not api_key and not is_legacy_glm_prefix:
            api_key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
        if not api_key:
            api_key = legacy_env_value("API_KEY")
        base_url = (
            primary_env_value("BASE_URL")
            or primary_env_value("ENDPOINT")
            or legacy_env_value("BASE_URL")
            or legacy_env_value("ENDPOINT")
            or default_base_url
        )
        system_prompt = env_value("SYSTEM_PROMPT") or None
        temperature_raw = env_value("TEMPERATURE", "0")
        timeout_raw = env_value("TIMEOUT_SECONDS", "60")
        max_retries_raw = env_value("MAX_RETRIES", "2")
        circuit_failure_threshold_raw = env_value("CIRCUIT_FAILURE_THRESHOLD", "2")
        circuit_cooldown_seconds_raw = env_value("CIRCUIT_COOLDOWN_SECONDS", "30")
        try:
            temperature = float(temperature_raw)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {prefix}TEMPERATURE value: {temperature_raw!r}"
            ) from exc
        try:
            timeout_seconds = float(timeout_raw)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {prefix}TIMEOUT_SECONDS value: {timeout_raw!r}"
            ) from exc
        try:
            max_retries = int(max_retries_raw)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {prefix}MAX_RETRIES value: {max_retries_raw!r}"
            ) from exc
        try:
            circuit_failure_threshold = int(circuit_failure_threshold_raw)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {prefix}CIRCUIT_FAILURE_THRESHOLD value: "
                f"{circuit_failure_threshold_raw!r}"
            ) from exc
        try:
            circuit_cooldown_seconds = float(circuit_cooldown_seconds_raw)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {prefix}CIRCUIT_COOLDOWN_SECONDS value: "
                f"{circuit_cooldown_seconds_raw!r}"
            ) from exc
        return cls(
            provider=provider,  # type: ignore[arg-type]
            model=model,
            api_key=api_key,
            base_url=base_url,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            circuit_failure_threshold=circuit_failure_threshold,
            circuit_cooldown_seconds=circuit_cooldown_seconds,
            system_prompt=system_prompt,
        )

    def validate(self) -> None:
        if self.provider not in {"qwen", "glm_code", "openai", "openai_compatible"}:
            raise ValueError(
                f"Unsupported agent provider: {self.provider!r}. "
                "Supported values: 'qwen', 'glm_code', 'openai', "
                "'openai_compatible'."
            )
        if not self.model:
            raise ValueError("Agent model is required.")
        if not self.api_key:
            raise ValueError("Agent API key is required.")
        if self.circuit_failure_threshold < 1:
            raise ValueError("Agent circuit failure threshold must be at least 1.")
        if self.circuit_cooldown_seconds <= 0:
            raise ValueError("Agent circuit cooldown must be greater than 0.")

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "baseUrl": self.base_url,
            "temperature": self.temperature,
            "timeoutSeconds": self.timeout_seconds,
            "maxRetries": self.max_retries,
            "circuitFailureThreshold": self.circuit_failure_threshold,
            "circuitCooldownSeconds": self.circuit_cooldown_seconds,
            "hasApiKey": bool(self.api_key),
        }


def build_chat_model_from_config(config: LangChainAgentConfig) -> BaseChatModel:
    """Build a tool-capable LangChain chat model from normalized config."""

    config.validate()
    kwargs: dict[str, Any] = {
        "model": config.model,
        "api_key": config.api_key,
        "temperature": config.temperature,
        "timeout": config.timeout_seconds,
        "max_retries": config.max_retries,
    }
    if config.provider in {"qwen", "glm_code", "openai_compatible"} and config.base_url:
        kwargs["base_url"] = config.base_url
    return ChatOpenAI(**kwargs)


class LangChainTableAgentAdapter:
    """High-level runtime that wires config, model creation, and table skills together."""

    def __init__(
        self,
        *,
        actor_user_id: str,
        table_id: str | None = None,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        request_id: str | None = None,
        config: LangChainAgentConfig | None = None,
        llm: BaseChatModel | None = None,
        allow_apply_tool: bool = False,
    ):
        self.actor_user_id = actor_user_id
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.request_id = request_id
        self.config = config or LangChainAgentConfig.from_env()
        self.allow_apply_tool = allow_apply_tool
        self.circuit_key = agent_model_circuit_key(
            provider=self.config.provider,
            model=self.config.model,
            base_url=self.config.base_url,
        )
        if llm is None:
            self.config.validate()
        self.llm = llm or build_chat_model_from_config(self.config)
        self.runner = TableSkillAgentRunner(
            llm=self.llm,
            actor_user_id=actor_user_id,
            table_id=table_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            request_id=request_id,
            system_prompt=self.config.system_prompt,
            allow_apply_tool=allow_apply_tool,
        )

    @classmethod
    def from_env(
        cls,
        *,
        actor_user_id: str,
        table_id: str | None = None,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        request_id: str | None = None,
        prefix: str = "QWEN_",
        llm: BaseChatModel | None = None,
        allow_apply_tool: bool = False,
    ) -> "LangChainTableAgentAdapter":
        return cls(
            actor_user_id=actor_user_id,
            table_id=table_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            request_id=request_id,
            config=LangChainAgentConfig.from_env(prefix=prefix),
            llm=llm,
            allow_apply_tool=allow_apply_tool,
        )

    def describe(self) -> dict[str, Any]:
        return {
            "actorUserId": self.actor_user_id,
            "workspaceId": self.workspace_id,
            "conversationId": self.conversation_id,
            "requestId": self.request_id,
            "config": self.config.to_public_dict(),
            "modelCircuit": get_agent_model_circuit_state(self.circuit_key),
            "allowApplyTool": self.allow_apply_tool,
            "toolCount": len(self.runner.tools),
            "toolNames": [tool.name for tool in self.runner.tools],
        }

    def invoke(
        self,
        *,
        user_input: str,
        chat_history: list[BaseMessage] | None = None,
        on_event=None,
    ) -> dict[str, Any]:
        try:
            result = self.runner.invoke(
                user_input=user_input,
                chat_history=chat_history,
                **({"on_event": on_event} if on_event else {}),
                before_execution=lambda: before_agent_model_call(
                    self.circuit_key,
                    provider=self.config.provider,
                    model=self.config.model,
                ),
            )
        except AgentModelUnavailableError:
            raise
        except Exception as exc:
            classification = classify_agent_model_failure(exc)
            if classification is None:
                release_agent_model_probe(self.circuit_key)
                raise
            failure_type, force_open = classification
            raise record_agent_model_failure(
                self.circuit_key,
                provider=self.config.provider,
                model=self.config.model,
                failure_threshold=self.config.circuit_failure_threshold,
                cooldown_seconds=self.config.circuit_cooldown_seconds,
                failure_type=failure_type,
                failure_message=str(exc),
                force_open=force_open,
            ) from exc
        if not (result.get("raw") or {}).get("preflight"):
            record_agent_model_success(self.circuit_key)
        result["runtime"] = self.describe()
        return result
