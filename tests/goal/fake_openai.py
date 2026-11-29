"""A loopback HTTP server that answers like OpenAI's Responses API."""

from __future__ import annotations

import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self


def _quiet(*_args: object, **_kwargs: object) -> None:
    """Stand in for the handler's request log, which would go to stderr."""


def response_body(text: str) -> dict[str, Any]:
    """Return a minimal Responses API document whose output text is ``text``."""
    part = {"type": "output_text", "text": text, "annotations": []}
    message = {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": "completed",
        "content": [part],
    }
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "fake",
        "status": "completed",
        "output": [message],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


class FakeOpenAi:
    """Serves scripted replies at ``/v1/responses`` and records each request."""

    _replies: list[str | int]
    _requests: list[dict[str, Any]]
    _server: ThreadingHTTPServer | None

    def __new__(cls, *replies: str | int) -> Self:
        self = super().__new__(cls)
        self._replies = list(replies)
        self._requests = []
        self._server = None
        return self

    def script(self, *replies: str | int) -> None:
        """Replace the scripted replies; an int answers with that HTTP error status."""
        self._replies[:] = replies

    @property
    def requests(self) -> list[dict[str, Any]]:
        """Return the JSON body of every request received, in order."""
        return self._requests

    @property
    def base_url(self) -> str:
        """Return the URL to put in ``OO_RATCHET_LLM_BASE_URL``."""
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_port}/v1"

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                fake._requests.append(json.loads(self.rfile.read(length)))
                reply = fake._replies.pop(0) if fake._replies else "{}"
                if isinstance(reply, int):
                    echo = self.headers.get("Authorization", "")
                    message = f"Incorrect API key provided: {echo}"
                    error = {
                        "error": {"message": message, "type": "invalid_request_error"}
                    }
                    body = json.dumps(error).encode()
                    status = reply
                else:
                    body = json.dumps(response_body(reply)).encode()
                    status = 200
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            log_message = _quiet

        return Handler

    @contextmanager
    def serving(self) -> Generator[Self]:
        """Serve on a free loopback port for the duration of the block."""
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        try:
            yield self
        finally:
            self._server.shutdown()
            self._server.server_close()
