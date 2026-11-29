"""Explicit tool-calling agent loop. The model chooses every tool call."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from agent.client import ModelResponse, OllamaClient, OllamaUnavailableError, ToolCall
from agent.context import AgentContext
from agent.diagnostics import (
    AgentDiagnostics,
    StepDiagnostic,
    detect_truncation,
    diagnostics_enabled,
    estimate_messages_tokens,
    tool_signature,
)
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
    task_reminder = _task_reminder(user_prompt, trace_input)
    diag = (
        AgentDiagnostics(task=task, model=model, context_limit=settings.ollama_num_ctx)
        if diagnostics_enabled()
        else None
    )
    if diag is not None:
        diag.notes.append("Live diagnostics enabled. Agent chooses every tool call.")
        diag.notes.append(f"Configured Ollama num_ctx={settings.ollama_num_ctx}.")

    while len(trace.steps) < limit:
        step_number = len(trace.steps) + 1
        request_message_count = len(messages)
        request_msg_tokens = request_tool_tokens = request_total_est = None
        if diag is not None:
            request_msg_tokens, request_tool_tokens, request_total_est = estimate_messages_tokens(
                messages, tools
            )
        try:
            response = client.chat(messages, tools)
        except OllamaUnavailableError as exc:
            trace.termination_reason = "ollama_unavailable"
            if diag is not None:
                diag.finish("ollama_unavailable", str(exc))
            raise AgentRunError(str(exc), trace) from exc
        except Exception as exc:
            trace.termination_reason = "model_error"
            if diag is not None:
                diag.finish("model_error", str(exc))
            raise AgentRunError(f"The model request failed: {exc}", trace) from exc

        response = _with_fallback_tools(response)
        if response.tool_calls:
            calls, results = _run_tools(response, context)
            messages.append(_assistant_tool_message(response))
            for call, result in zip(calls, results):
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": call.name,
                        "content": json.dumps(to_public(result)),
                    }
                )
            public_calls = [
                {
                    "name": call.name,
                    "arguments": to_public(_display_arguments(call.arguments)),
                    "result": to_public(result),
                }
                for call, result in zip(calls, results)
            ]
            trace.steps.append(TraceStep(step=step_number, tool_calls=public_calls))
            if diag is not None:
                _record_tool_step(
                    diag,
                    step_number=step_number,
                    response=response,
                    message_count=request_message_count,
                    msg_tokens=request_msg_tokens or 0,
                    tool_tokens=request_tool_tokens or 0,
                    total_est=request_total_est or 0,
                    public_calls=public_calls,
                )
            continue

        parsed, errors = _parse_final(response.content, output_model)
        parse_errors = list(errors)
        army_errors: list[str] = []
        if parsed is not None and not errors:
            army_errors = list(validate_output(parsed) or [])
            errors = army_errors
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
            if diag is not None:
                _record_final_step(
                    diag,
                    step_number=step_number,
                    response=response,
                    message_count=request_message_count,
                    msg_tokens=request_msg_tokens or 0,
                    tool_tokens=request_tool_tokens or 0,
                    total_est=request_total_est or 0,
                    parse_errors=parse_errors,
                    army_errors=army_errors,
                    termination="success",
                )
                diag.finish("success")
            return parsed, trace
        if diag is not None:
            _record_final_step(
                diag,
                step_number=step_number,
                response=response,
                message_count=request_message_count,
                msg_tokens=request_msg_tokens or 0,
                tool_tokens=request_tool_tokens or 0,
                total_est=request_total_est or 0,
                parse_errors=parse_errors,
                army_errors=army_errors or errors,
                termination="invalid_final_output_retry",
            )
        _append_invalid_output_retry(messages, parsed, errors, task_reminder)

    trace.termination_reason = "max_steps"
    trace.simulation_count = context.simulation_count
    message = _max_steps_error_message(limit, trace)
    if diag is not None:
        diag.finish("max_steps", message)
    raise AgentRunError(message, trace)


def _task_reminder(user_prompt: str, trace_input: dict) -> str:
    parts = [
        "Keep the original task constraints:",
        user_prompt.strip(),
    ]
    faction = trace_input.get("faction")
    budget = trace_input.get("budget")
    if faction or budget is not None:
        parts.append(f"(faction={faction!s}, budget={budget!s})")
    return " ".join(parts)


def _append_invalid_output_retry(
    messages: list[dict],
    parsed: BaseModel | None,
    errors: list[str],
    task_reminder: str,
) -> None:
    """Keep retries compact: no thinking dumps, replace prior retry pairs."""
    while len(messages) >= 2:
        last = messages[-1]
        prev = messages[-2]
        if (
            last.get("role") == "user"
            and str(last.get("content") or "").startswith("The output was invalid:")
            and prev.get("role") == "assistant"
            and not prev.get("tool_calls")
        ):
            messages.pop()
            messages.pop()
            continue
        break
    attempt = json.dumps(to_public(parsed), ensure_ascii=False) if parsed is not None else ""
    messages.append({"role": "assistant", "content": attempt})
    messages.append(
        {
            "role": "user",
            "content": (
                "The output was invalid: "
                + " ".join(errors)
                + " Fix it using the tools if needed, then return only the corrected JSON object. "
                + task_reminder
            ),
        }
    )


def _max_steps_error_message(limit: int, trace: AgentTrace) -> str:
    recent: list[str] = []
    for step in reversed(trace.steps):
        for error in step.validation_errors:
            if error and error not in recent:
                recent.append(error)
            if len(recent) >= 3:
                break
        if len(recent) >= 3:
            break
    detail = " ".join(recent) if recent else "No valid final army JSON was accepted."
    return (
        f"The agent reached the maximum of {limit} steps without producing a valid army. "
        f"Last issues: {detail} "
        f"This is an agent loop failure, not an Ollama outage."
    )


def _record_tool_step(
    diag: AgentDiagnostics,
    *,
    step_number: int,
    response: ModelResponse,
    message_count: int,
    msg_tokens: int,
    tool_tokens: int,
    total_est: int,
    public_calls: list[dict],
) -> None:
    context_limit = response.context_limit or diag.context_limit
    if response.context_limit:
        diag.context_limit = response.context_limit
    truncated, truncation_notes = detect_truncation(
        context_limit=context_limit,
        prompt_tokens=response.prompt_tokens,
        estimated_total=total_est,
        done_reason=response.done_reason,
    )
    repeats: list[str] = []
    parsed_calls: list[dict] = []
    tool_results: list[dict] = []
    for item in public_calls:
        name = str(item.get("name") or "")
        arguments = item.get("arguments")
        signature = tool_signature(name, arguments)
        if signature in diag.seen_tool_signatures:
            repeats.append(signature)
        diag.seen_tool_signatures.append(signature)
        parsed_calls.append({"name": name, "arguments": arguments})
        tool_results.append({"name": name, "result": item.get("result")})
    diag.record_step(
        StepDiagnostic(
            step=step_number,
            llm_duration_ms=response.duration_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            estimated_message_tokens=msg_tokens,
            estimated_tools_tokens=tool_tokens,
            estimated_total_input_tokens=total_est,
            context_limit=context_limit,
            context_truncation_suspected=truncated,
            truncation_notes=truncation_notes,
            raw_model_response=_raw_response_text(response),
            parsed_tool_calls=parsed_calls,
            tool_results=tool_results,
            repeated_tool_calls=repeats,
            termination_condition="tool_calls",
            done_reason=response.done_reason,
            message_count=message_count,
        )
    )


def _record_final_step(
    diag: AgentDiagnostics,
    *,
    step_number: int,
    response: ModelResponse,
    message_count: int,
    msg_tokens: int,
    tool_tokens: int,
    total_est: int,
    parse_errors: list[str],
    army_errors: list[str],
    termination: str,
) -> None:
    context_limit = response.context_limit or diag.context_limit
    if response.context_limit:
        diag.context_limit = response.context_limit
    truncated, truncation_notes = detect_truncation(
        context_limit=context_limit,
        prompt_tokens=response.prompt_tokens,
        estimated_total=total_est,
        done_reason=response.done_reason,
    )
    diag.record_step(
        StepDiagnostic(
            step=step_number,
            llm_duration_ms=response.duration_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            estimated_message_tokens=msg_tokens,
            estimated_tools_tokens=tool_tokens,
            estimated_total_input_tokens=total_est,
            context_limit=context_limit,
            context_truncation_suspected=truncated,
            truncation_notes=truncation_notes,
            raw_model_response=_raw_response_text(response),
            army_validation_errors=list(army_errors),
            final_response_parsing_errors=list(parse_errors),
            termination_condition=termination,
            done_reason=response.done_reason,
            message_count=message_count,
        )
    )


def _raw_response_text(response: ModelResponse) -> str:
    if response.raw_message is not None:
        try:
            return json.dumps(response.raw_message, ensure_ascii=False, default=str)
        except TypeError:
            pass
    payload = {
        "content": response.content,
        "tool_calls": [
            {"name": call.name, "arguments": call.arguments, "id": call.call_id}
            for call in response.tool_calls
        ],
    }
    return json.dumps(payload, ensure_ascii=False, default=str)


def _run_tools(response: ModelResponse, context: AgentContext) -> tuple[list[ToolCall], list[dict]]:
    calls = response.tool_calls
    results = [execute_tool(call.name, call.arguments, context) for call in calls]
    return calls, results


def _assistant_tool_message(response: ModelResponse) -> dict:
    """Store tool calls without raw thinking dumps in history."""
    message: dict = {"role": "assistant", "content": ""}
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


def _looks_like_tool_call(payload: dict) -> bool:
    return bool(payload.get("name") and "arguments" in payload and "units" not in payload)


def _parse_final(content: str, output_model: type[BaseModel]) -> tuple[BaseModel | None, list[str]]:
    candidates = extract_json_dicts(content)
    if not candidates:
        return None, ["The response did not contain a JSON object."]

    schema_errors: list[str] = []
    saw_non_tool = False
    # Prefer the last schema-valid object so reasoning examples do not win.
    for payload in reversed(candidates):
        if _looks_like_tool_call(payload):
            continue
        saw_non_tool = True
        try:
            return output_model.model_validate(payload), []
        except ValidationError as exc:
            schema_errors = [
                f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
            ]
    if not saw_non_tool:
        return None, [
            "That JSON looks like a tool call. Either call a tool or return the final army JSON."
        ]
    return None, schema_errors or ["The response did not contain a JSON object matching the required schema."]


def _with_fallback_tools(response: ModelResponse) -> ModelResponse:
    if response.tool_calls:
        return response
    found = _tool_calls_in_text(response.content or "")
    if found:
        return _copy_response(response, tool_calls=found)
    for payload in extract_json_dicts(response.content or ""):
        if _looks_like_tool_call(payload):
            return _copy_response(
                response,
                tool_calls=[
                    ToolCall(name=str(payload["name"]), arguments=payload.get("arguments") or {})
                ],
            )
    return response


def _copy_response(response: ModelResponse, *, tool_calls: list[ToolCall]) -> ModelResponse:
    """Keep diagnostic metadata when synthesizing tool calls from text."""
    return ModelResponse(
        content=response.content,
        tool_calls=tool_calls,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        duration_ms=response.duration_ms,
        done_reason=response.done_reason,
        raw_message=response.raw_message,
        context_limit=response.context_limit,
    )


def _tool_calls_in_text(text: str) -> list[ToolCall]:
    cleaned = strip_thinking(text)
    calls = []
    for match in re.finditer(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", cleaned, flags=re.DOTALL):
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        name = payload.get("name") or payload.get("tool")
        if name:
            calls.append(ToolCall(name=str(name), arguments=payload.get("arguments") or {}))
    return calls


def strip_thinking(text: str) -> str:
    """Remove model thinking, including orphan closing tags."""
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think>.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if re.search(r"</think>", cleaned, flags=re.IGNORECASE):
        cleaned = re.split(r"</think>", cleaned, flags=re.IGNORECASE)[-1]
    return cleaned.strip()


def extract_json_dicts(text: str) -> list[dict]:
    """Return every top-level JSON object found after thinking is removed."""
    cleaned = strip_thinking(text)
    if not cleaned:
        return []
    objects: list[dict] = []
    seen: set[str] = set()

    def _add(payload: object) -> None:
        if not isinstance(payload, dict):
            return
        key = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        if key in seen:
            return
        seen.add(key)
        objects.append(payload)

    for match in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL):
        try:
            _add(json.loads(match.group(1)))
        except json.JSONDecodeError:
            continue

    for candidate in _balanced_json_slices(cleaned):
        try:
            _add(json.loads(candidate))
        except json.JSONDecodeError:
            continue
    return objects


def _balanced_json_slices(text: str) -> list[str]:
    slices: list[str] = []
    i = 0
    length = len(text)
    while i < length:
        if text[i] != "{":
            i += 1
            continue
        depth = 0
        in_string = False
        escape = False
        end = None
        for j in range(i, length):
            ch = text[j]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end is None:
            i += 1
            continue
        slices.append(text[i : end + 1])
        i = end + 1
    return slices


def extract_json_object(text: str) -> dict | None:
    """Best-effort single object: prefer the last non-tool-call JSON dict."""
    candidates = extract_json_dicts(text)
    if not candidates:
        return None
    for payload in reversed(candidates):
        if not _looks_like_tool_call(payload):
            return payload
    return candidates[-1]


def _final_message(content: str, parsed: BaseModel | None) -> str | None:
    """Store the JSON answer, not the model's private reasoning."""
    if parsed is not None:
        return json.dumps(to_public(parsed))
    payload = extract_json_object(content)
    if isinstance(payload, dict):
        return json.dumps(to_public(payload))
    return _clip(strip_thinking(content))


def _clip(text: str | None, limit: int = 4000) -> str | None:
    if not text:
        return None
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "..."
