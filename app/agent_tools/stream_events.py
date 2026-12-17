"""Public progress only: never forward tool arguments or model reasoning."""
from langchain_core.callbacks import BaseCallbackHandler


class AgentStreamCallback(BaseCallbackHandler):
    def __init__(self, emit):
        self.emit = emit

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.emit({"type": "status", "phase": "thinking"})

    def on_llm_new_token(self, token, **kwargs):
        if token:
            self.emit({"type": "delta", "text": token})

    def on_tool_start(self, serialized, input_str, **kwargs):
        self.emit({"type": "status", "phase": "tool", "tool": (serialized or {}).get("name", "")})

    def on_tool_end(self, output, **kwargs):
        self.emit({"type": "status", "phase": "thinking"})

    def on_retry(self, retry_state, **kwargs):
        self.emit({"type": "status", "phase": "retrying"})
