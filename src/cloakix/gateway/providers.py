"""Optional outbound text-only adapters. Destination and model are server configuration."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from ._wire import parse_object
from .service import Message
from .sessions import TOKEN

Dialect = Literal["openai", "ollama", "anthropic", "gemini"]


def _plain(message: Mapping[str, Any]) -> str:
    if (
        message.get("role") != "assistant"
        or message.get("tool_calls")
        or message.get("function_call")
    ):
        raise ValueError("Unsupported response")
    return _text(message["content"])


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected provider text")
    return value


def _reply(dialect: Dialect, data: dict[str, Any]) -> str:
    if "error" in data:
        raise ValueError("Provider error")
    if dialect == "openai":
        (choice,) = data["choices"]
        if choice["finish_reason"] != "stop":
            raise ValueError("Incomplete response")
        return _plain(choice["message"])
    if dialect == "ollama":
        if data["done"] is not True or data.get("done_reason", "stop") != "stop":
            raise ValueError("Incomplete response")
        return _plain(data["message"])
    if dialect == "anthropic":
        if data["stop_reason"] != "end_turn" or data["role"] != "assistant":
            raise ValueError("Incomplete response")
        parts = data["content"]
        if not all(x["type"] == "text" for x in parts):
            raise ValueError("Unsupported content")
    else:
        (candidate,) = data["candidates"]
        content = candidate["content"]
        if candidate["finishReason"] != "STOP" or content["role"] != "model":
            raise ValueError("Incomplete response")
        parts = content["parts"]
        if not all(set(x) == {"text"} for x in parts):
            raise ValueError("Unsupported content")
    return "".join(_text(x["text"]) for x in parts)


class HTTPProvider:
    """Pass as Gateway(provider=...). No redirects, automatic retries or response streaming."""

    def __init__(
        self,
        dialect: Dialect,
        endpoint: str,
        model: str,
        *,
        credential: Callable[[], str] | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        url = urlsplit(endpoint)
        if (
            dialect not in ("openai", "ollama", "anthropic", "gemini")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or not model.strip()
            or "\\" in endpoint
            or any(c.isspace() for c in endpoint)
        ):
            raise ValueError("Invalid provider configuration")
        loopback = url.hostname in ("localhost", "127.0.0.1", "::1")
        if url.scheme != "https" and not (url.scheme == "http" and loopback):
            raise ValueError("Use HTTPS outside loopback")
        # A cold local Ollama runner loads weights and warms the GPU before
        # replying. Keep connection and write timeouts short and never retry.
        self._timeout = httpx.Timeout(20, read=120) if dialect == "ollama" and loopback else 20
        self.dialect = dialect
        self.endpoint = endpoint
        self.model = model
        self.credential = credential
        self.transport = transport

    def _payload(self, messages: tuple[Message, ...]) -> dict[str, Any]:
        if any(m.role == "tool" for m in messages):
            raise ValueError("Tool conversations require a dedicated adapter")
        rows = [{"role": m.role, "content": m.content} for m in messages]
        body: dict[str, Any]
        if self.dialect in ("openai", "ollama"):
            body = {"model": self.model, "messages": rows, "stream": False}
            if self.dialect == "ollama" and any(TOKEN.search(m.content) for m in messages):
                # Minimize sampling variation and don't penalize repeated placeholder text.
                body["options"] = {"temperature": 0, "repeat_penalty": 1.0}
            return body
        system = rows.pop(0)["content"] if rows and rows[0]["role"] == "system" else None
        if not rows or any(m["role"] == "system" for m in rows):
            raise ValueError("Only a leading system message is supported")
        if self.dialect == "anthropic":
            body = {"model": self.model, "max_tokens": 1024, "messages": rows}
            if system:
                body["system"] = system
        else:
            # The Gemini generateContent endpoint already includes the model path.
            body = {
                "contents": [
                    {
                        "role": "model" if m["role"] == "assistant" else "user",
                        "parts": [{"text": m["content"]}],
                    }
                    for m in rows
                ]
            }
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def __call__(self, messages: tuple[Message, ...]) -> Iterable[str]:
        body = self._payload(messages)
        headers = {"Accept-Encoding": "identity"}
        if self.dialect == "anthropic":
            headers["anthropic-version"] = "2023-06-01"
        if self.credential:
            key = _text(self.credential())
            if self.dialect == "anthropic":
                headers["x-api-key"] = key
            elif self.dialect == "gemini":
                headers["x-goog-api-key"] = key
            else:
                headers["Authorization"] = "Bearer " + key
        with (
            httpx.Client(
                transport=self.transport,
                timeout=self._timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client,
            client.stream("POST", self.endpoint, json=body, headers=headers) as response,
        ):
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Unsupported response encoding")
            raw = bytearray()
            for chunk in response.iter_bytes():
                if len(raw) + len(chunk) > 262144:
                    raise ValueError("Response too large")
                raw.extend(chunk)
        yield _reply(self.dialect, parse_object(raw))
