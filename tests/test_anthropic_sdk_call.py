"""One query through the installed ``anthropic`` package to a local server.

The other AnthropicAPIClient tests replace the whole module with a mock, so
they pass whatever the SDK does. This one fails if an SDK release refuses an
argument that core sends, or returns a reply that core cannot read.
"""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from multiplai_core.model_client import AnthropicAPIClient

REPLY = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-opus-5-6",
    "content": [{"type": "text", "text": "hel"}, {"type": "text", "text": "lo "}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 1, "output_tokens": 1},
}


def test_query_through_the_installed_sdk(monkeypatch):
    bodies = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["content-length"])
            bodies.append((self.path, json.loads(self.rfile.read(length))))
            out = json.dumps(REPLY).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    for name in ("HTTP_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        reply = asyncio.run(
            AnthropicAPIClient("fake-key").query(
                "s" * 5000,
                [{"role": "user", "content": "hi"}],
                model="claude-opus-5-6",
                max_tokens=100,
                temperature=0.2,
                thinking={"type": "disabled"},
                prompt_cache_ttl="1h",
            )
        )
    finally:
        server.shutdown()
        server.server_close()

    assert reply.content == "hello"
    [(path, body)] = bodies
    assert path == "/v1/messages"
    assert body == {
        "model": "claude-opus-5-6",
        "max_tokens": 100,
        "messages": [{"role": "user", "content": "hi"}],
        "thinking": {"type": "disabled"},
        "system": [
            {
                "type": "text",
                "text": "s" * 5000,
                "cache_control": {"type": "ephemeral", "ttl": "1h"},
            }
        ],
    }
