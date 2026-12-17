"""Run in a fresh process. Exercise the model adapter with a loopback-only stub."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from threading import Thread


class LocalModel(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/chat/completions"
        assert request["model"] == "community-test"
        assert request["tools"]
        response = {"id": "test", "object": "chat.completion.chunk", "created": 1,
                    "model": request["model"], "choices": [{"index": 0,
                    "delta": {"role": "assistant", "content": "demo-response"},
                    "finish_reason": "stop"}]}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(("data: " + json.dumps(response) + "\n\ndata: [DONE]\n\n").encode())


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), LocalModel) as server:
        os.environ.update(QWEN_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                          QWEN_MODEL="community-test", QWEN_KEY="local-placeholder",
                          QWEN_API_KEY="local-placeholder", LANGCHAIN_TRACING_V2="false",
                          LANGSMITH_TRACING="false", PYTHON_DOTENV_DISABLED="1")
        Thread(target=server.serve_forever, daemon=True).start()
        from app.services.table_agent_service_v2 import chat_with_table_agent_v2
        result = chat_with_table_agent_v2(table_id="test", actor_user_id="test",
                                          user_input="Say demo-response")
        assert "demo-response" in str(result), result
        print("OK: local model endpoint, tool definitions, agent response")
