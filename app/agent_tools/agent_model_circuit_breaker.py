from __future__ import annotations

import math
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(slots=True)
class AgentModelCircuitState:
    state: str = "closed"
    consecutive_failures: int = 0
    opened_until: float = 0.0
    probe_in_flight: bool = False
    last_failure_type: str | None = None
    last_failure_message: str | None = None


class AgentModelUnavailableError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        retry_after_seconds: int,
        circuit_state: str,
        call_attempted: bool,
        state_unknown: bool,
        failure_type: str | None = None,
    ):
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.retry_after_seconds = retry_after_seconds
        self.circuit_state = circuit_state
        self.call_attempted = call_attempted
        self.state_unknown = state_unknown
        self.failure_type = failure_type

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": False,
            "type": "agent_model_unavailable",
            "content": str(self),
            "provider": self.provider,
            "model": self.model,
            "retryAfterSeconds": self.retry_after_seconds,
            "circuitState": self.circuit_state,
            "modelCallAttempted": self.call_attempted,
            "stateUnknown": self.state_unknown,
            "previewGenerated": None if self.state_unknown else False,
            "tableChanged": None if self.state_unknown else False,
            "recommendRefresh": self.state_unknown,
            "failureType": self.failure_type,
        }


_LOCK = threading.RLock()
_STATES: dict[str, AgentModelCircuitState] = {}


def agent_model_circuit_key(*, provider: str, model: str, base_url: str | None) -> str:
    return "|".join(
        [provider.strip().lower(), (base_url or "").strip().lower(), model.strip()]
    )


def reset_agent_model_circuits() -> None:
    with _LOCK:
        _STATES.clear()


def _retry_after(state: AgentModelCircuitState, now: float) -> int:
    return max(0, math.ceil(state.opened_until - now))


def get_agent_model_circuit_state(
    key: str,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    current_time = time.monotonic() if now is None else now
    with _LOCK:
        state = _STATES.get(key) or AgentModelCircuitState()
        public_state = state.state
        if state.state == "open" and current_time >= state.opened_until:
            public_state = "half_open"
        payload = asdict(state)
        payload["state"] = public_state
        payload["retryAfterSeconds"] = _retry_after(state, current_time)
        payload.pop("opened_until", None)
        payload.pop("probe_in_flight", None)
        return payload


def before_agent_model_call(
    key: str,
    *,
    provider: str,
    model: str,
    now: float | None = None,
) -> None:
    current_time = time.monotonic() if now is None else now
    with _LOCK:
        state = _STATES.setdefault(key, AgentModelCircuitState())
        if state.state != "open":
            return
        if current_time < state.opened_until:
            retry_after = _retry_after(state, current_time)
            raise AgentModelUnavailableError(
                (
                    "当前 Agent 所连接的大模型服务暂时不可用，系统已暂停继续请求。"
                    f"本次未调用模型、未生成变更预览，也未修改表格，请在约 {retry_after} 秒后重试"
                    "或检查 Agent 模型配置。"
                ),
                provider=provider,
                model=model,
                retry_after_seconds=retry_after,
                circuit_state="open",
                call_attempted=False,
                state_unknown=False,
                failure_type=state.last_failure_type,
            )
        if state.probe_in_flight:
            raise AgentModelUnavailableError(
                "当前 Agent 所连接的大模型服务正在恢复探测，请稍后重试。本次未调用模型，也未修改表格。",
                provider=provider,
                model=model,
                retry_after_seconds=1,
                circuit_state="half_open",
                call_attempted=False,
                state_unknown=False,
                failure_type=state.last_failure_type,
            )
        state.state = "half_open"
        state.probe_in_flight = True


def record_agent_model_success(key: str) -> None:
    with _LOCK:
        _STATES[key] = AgentModelCircuitState()


def release_agent_model_probe(key: str) -> None:
    with _LOCK:
        state = _STATES.get(key)
        if state is None:
            return
        if state.state == "half_open":
            state.state = "closed"
        state.probe_in_flight = False


def record_agent_model_failure(
    key: str,
    *,
    provider: str,
    model: str,
    failure_threshold: int,
    cooldown_seconds: float,
    failure_type: str,
    failure_message: str,
    force_open: bool = False,
    now: float | None = None,
) -> AgentModelUnavailableError:
    current_time = time.monotonic() if now is None else now
    threshold = max(1, int(failure_threshold))
    cooldown = max(1.0, float(cooldown_seconds))
    with _LOCK:
        state = _STATES.setdefault(key, AgentModelCircuitState())
        state.consecutive_failures += 1
        state.last_failure_type = failure_type
        state.last_failure_message = failure_message[:500]
        should_open = (
            force_open
            or state.state == "half_open"
            or state.consecutive_failures >= threshold
        )
        if should_open:
            state.state = "open"
            state.opened_until = current_time + cooldown
        else:
            state.state = "closed"
            state.opened_until = 0.0
        state.probe_in_flight = False
        retry_after = _retry_after(state, current_time)
        circuit_state = state.state

    status_text = (
        f"系统已暂停继续请求，约 {retry_after} 秒后允许恢复探测。"
        if circuit_state == "open"
        else "本次请求失败，尚未达到熔断阈值。"
    )
    return AgentModelUnavailableError(
        (
            "当前 Agent 所连接的大模型服务调用失败。"
            f"{status_text}"
            "由于调用过程中可能已经执行工具，系统无法确认本轮表格状态，请刷新表格后再重试或检查 Agent 模型配置。"
        ),
        provider=provider,
        model=model,
        retry_after_seconds=retry_after,
        circuit_state=circuit_state,
        call_attempted=True,
        state_unknown=True,
        failure_type=failure_type,
    )


def classify_agent_model_failure(exc: BaseException) -> tuple[str, bool] | None:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        class_name = type(current).__name__.lower()
        module_name = type(current).__module__.lower()
        message = str(current).lower()
        status_code = getattr(current, "status_code", None)

        if status_code in {401, 403} or class_name in {
            "authenticationerror",
            "permissiondeniederror",
        }:
            return "model_configuration", True
        if status_code == 429 or "ratelimit" in class_name or "rate limit" in message:
            return "model_rate_limited", False
        if isinstance(status_code, int) and status_code >= 500:
            return "model_server_error", False
        if (
            class_name
            in {
                "apiconnectionerror",
                "apitimeouterror",
                "connecterror",
                "connecttimeout",
                "readtimeout",
                "writetimeout",
                "pooltimeout",
                "timeoutexception",
                "transporterror",
            }
            or module_name.startswith(("httpx", "httpcore"))
            or any(
                marker in message
                for marker in (
                    "connection error",
                    "connection refused",
                    "connection reset",
                    "timed out",
                    "timeout",
                    "temporary failure",
                    "service unavailable",
                    "bad gateway",
                    "gateway timeout",
                )
            )
        ):
            return "model_connection_error", False

        next_exception = current.__cause__ or current.__context__
        current = next_exception if isinstance(next_exception, BaseException) else None
    return None
