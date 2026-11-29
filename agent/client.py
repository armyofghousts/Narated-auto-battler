"""Ollama chat client with bounded retries and timeouts."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from config import get_settings


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


class OllamaUnavailableError(Exception):
    """The local Ollama service cannot be reached or the model request failed."""


@dataclass
class ToolCall:
    name: str
    arguments: object
    call_id: str = ""


@dataclass
class ModelResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class OllamaClient:
    def __init__(self, host: str | None = None, model: str | None = None, timeout: float | None = None) -> None:
        settings = get_settings()
        self.host = (host or settings.ollama_host).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = timeout if timeout is not None else settings.ollama_timeout_seconds
        self.retries = _env_int("OLLAMA_RETRIES", 2)

    def chat(self, messages: list[dict], tools: list[dict] | None = None, *, force_json: bool = False) -> ModelResponse:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.1 if not force_json else 0.2},
        }
        predict = os.getenv("OLLAMA_NUM_PREDICT", "").strip()
        if predict:
            payload["options"]["num_predict"] = int(predict)
        if tools:
            payload["tools"] = tools
        if force_json:
            payload["format"] = "json"
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                return self._post(payload)
            except OllamaUnavailableError:
                raise
            except (TimeoutError, urllib.error.URLError, ConnectionError) as exc:
                last_error = exc
                if attempt >= self.retries:
                    break
        raise OllamaUnavailableError(
            "Ollama is not available. Start Ollama, download the configured model, "
            "or continue without the AI features. "
            f"Details: {last_error}"
        ) from last_error

    def _post(self, payload: dict) -> ModelResponse:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.host}/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (404, 502, 503):
                raise OllamaUnavailableError(
                    f"Ollama returned HTTP {exc.code}. Check that Ollama is running and that the model '{self.model}' is pulled."
                ) from exc
            raise OllamaUnavailableError(f"Ollama returned HTTP {exc.code}. {detail}") from exc
        except TimeoutError as exc:
            raise TimeoutError("The Ollama request timed out.") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError):
                raise TimeoutError("The Ollama request timed out.") from exc
            raise
        message = body.get("message") or {}
        return ModelResponse(content=message.get("content") or "", tool_calls=_parse_tool_calls(message))


def _parse_tool_calls(message: dict) -> list[ToolCall]:
    calls = []
    for raw in message.get("tool_calls") or []:
        function = raw.get("function") or raw
        name = function.get("name") or raw.get("name") or ""
        arguments = function.get("arguments")
        if arguments is None:
            arguments = {}
        calls.append(ToolCall(name=name, arguments=arguments, call_id=str(raw.get("id") or "")))
    return calls
