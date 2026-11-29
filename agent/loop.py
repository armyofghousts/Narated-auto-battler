"""Explicit tool-calling agent loop. The model chooses every tool call."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from agent.client import ModelResponse, OllamaClient, OllamaUnavailableError, ToolCall
from agent.context import AgentContext
from agent.tools import execute_tool, tool_specs
from models.agent import AgentTrace, TraceStep
from serialization import to_public


class AgentRunError(Exception):
    def __init__(self, message: str, trace: AgentTrace):
        super().__init__(message)
        self.trace = trace


def run_agent(
    *,
    task: str,
    system_prompt: str,
    user_prompt: str,
    output_model: type[BaseModel],
    context: AgentContext,
    validate_output,
    trace_input: dict,
    client: OllamaClient | None = None,
    max_steps: int | None = None,
    model_name: str | None = None,
) -> tuple[BaseModel, AgentTrace]:
    from config import get_settings

    settings = get_settings()
    client = client or OllamaClient()
    limit = max_steps if max_steps is not None else settings.agent_max_steps
    if limit < 1:
        raise ValueError("The agent step limit must be at least 1.")
    model = model_name or getattr(client, "model", settings.ollama_model)
    trace = AgentTrace(task=task, model=model, input=trace_input, termination_reason="running")
    messages: list[dict] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    tools = tool_specs()

    while len(trace.steps) < limit:
        step_number = len(trace.steps) + 1
        try:
            response = client.chat(messages, tools)
        except OllamaUnavailableError as exc:
            trace.termination_reason = "ollama_unavailable"
            raise AgentRunError(str(exc), trace) from exc
        except Exception as exc:
            trace.termination_reason = "model_error"
            raise AgentRunError(f"The model request failed: {exc}", trace) from exc

        response = _with_fallback_tools(response)
        if response.tool_calls:
            calls, results = _run_tools(response, context)
            messages.append(_assistant_message(response))
            for call, result in zip(calls, results):
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": call.name,
                        "content": json.dumps(to_public(result)),
                    }
                )
            trace.steps.append(
                TraceStep(
                    step=step_number,
                    tool_calls=[
                        {
                            "name": call.name,
                            "arguments": to_public(_display_arguments(call.arguments)),
                            "result": to_public(result),
                        }
                        for call, result in zip(calls, results)
                    ],
                )
            )
            continue

        parsed, errors = _parse_final(response.content, output_model)
        if parsed is not None and not errors:
            errors = list(validate_output(parsed) or [])
        trace.steps.append(
            TraceStep(
                step=step_number,
                validation_errors=errors,
                assistant_message=_final_message(response.content, parsed),
            )
        )
        trace.validation_errors.extend(errors)
        if parsed is not None and not errors:
            trace.final_output = to_public(parsed)
            trace.termination_reason = "success"
            trace.simulation_count = context.simulation_count
            return parsed, trace
        messages.append(_assistant_message(response))
        messages.append(
            {
                "role": "user",
                "content": "The output was invalid: "
                + " ".join(errors)
                + " Fix it using the tools if needed, then return only the corrected JSON object.",
            }
        )

    trace.termination_reason = "max_steps"
    trace.simulation_count = context.simulation_count
    raise AgentRunError(
        f"The agent reached the maximum of {limit} steps before it could finish.",
        trace,
    )


def _run_tools(response: ModelResponse, context: AgentContext) -> tuple[list[ToolCall], list[dict]]:
    calls = response.tool_calls
    results = [execute_tool(call.name, call.arguments, context) for call in calls]
    return calls, results


def _assistant_message(response: ModelResponse) -> dict:
    message: dict = {"role": "assistant", "content": response.content or ""}
    if response.tool_calls:
        message["tool_calls"] = [
            {
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": _display_arguments(call.arguments),
                },
            }
            for call in response.tool_calls
        ]
    return message


def _display_arguments(arguments: object) -> object:
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            return arguments
        return parsed
    return arguments if arguments is not None else {}


def _parse_final(content: str, output_model: type[BaseModel]) -> tuple[BaseModel | None, list[str]]:
    payload = extract_json_object(content)
    if not isinstance(payload, dict):
        return None, ["The response did not contain a JSON object."]
    if "name" in payload and "arguments" in payload and "units" not in payload:
        return None, ["That JSON looks like a tool call. Either call a tool or return the final army JSON."]
    try:
        return output_model.model_validate(payload), []
    except ValidationError as exc:
        return None, [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()]


def _with_fallback_tools(response: ModelResponse) -> ModelResponse:
    if response.tool_calls:
        return response
    found = _tool_calls_in_text(response.content or "")
    if found:
        return ModelResponse(content=response.content, tool_calls=found)
    payload = extract_json_object(response.content or "")
    if (
        isinstance(payload, dict)
        and payload.get("name")
        and "arguments" in payload
        and "units" not in payload
    ):
        return ModelResponse(
            content=response.content,
            tool_calls=[ToolCall(name=str(payload["name"]), arguments=payload.get("arguments") or {})],
        )
    return response


def _tool_calls_in_text(text: str) -> list[ToolCall]:
    calls = []
    for match in re.finditer(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", text, flags=re.DOTALL):
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        name = payload.get("name") or payload.get("tool")
        if name:
            calls.append(ToolCall(name=str(name), arguments=payload.get("arguments") or {}))
    return calls


def extract_json_object(text: str) -> dict | None:
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think>.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            candidate = cleaned[start : end + 1]
    if not candidate:
        return None
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _final_message(content: str, parsed: BaseModel | None) -> str | None:
    """Store the JSON answer, not the model's private reasoning."""
    if parsed is not None:
        return json.dumps(to_public(parsed))
    payload = extract_json_object(content)
    if isinstance(payload, dict):
        return json.dumps(to_public(payload))
    return _clip(content)


def _clip(text: str | None, limit: int = 4000) -> str | None:
    if not text:
        return None
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "..."
