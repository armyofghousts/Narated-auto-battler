"""Real-time diagnostic logging for agent runs. Does not change agent decisions."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def diagnostics_enabled() -> bool:
    raw = os.getenv("AGENT_DIAGNOSTICS", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def estimate_tokens(text: str) -> int:
    """Rough token estimate when Ollama does not report counts (~4 chars/token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


@dataclass
class StepDiagnostic:
    step: int
    llm_duration_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    estimated_message_tokens: int | None = None
    estimated_tools_tokens: int | None = None
    estimated_total_input_tokens: int | None = None
    context_limit: int | None = None
    context_truncation_suspected: bool = False
    truncation_notes: list[str] = field(default_factory=list)
    raw_model_response: str | None = None
    parsed_tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    repeated_tool_calls: list[str] = field(default_factory=list)
    army_validation_errors: list[str] = field(default_factory=list)
    final_response_parsing_errors: list[str] = field(default_factory=list)
    termination_condition: str | None = None
    done_reason: str | None = None
    message_count: int | None = None


@dataclass
class AgentDiagnostics:
    task: str
    model: str
    context_limit: int
    started_at: float = field(default_factory=time.time)
    steps: list[StepDiagnostic] = field(default_factory=list)
    seen_tool_signatures: list[str] = field(default_factory=list)
    termination_reason: str | None = None
    notes: list[str] = field(default_factory=list)

    def record_step(self, step: StepDiagnostic) -> None:
        self.steps.append(step)
        _emit_step(self, step)

    def finish(self, reason: str, extra: str | None = None) -> Path | None:
        self.termination_reason = reason
        if extra:
            self.notes.append(extra)
        _emit_line(
            f"[agent-diag] TERMINATION task={self.task} reason={reason}"
            + (f" detail={extra}" if extra else "")
        )
        return self.write()

    def write(self) -> Path | None:
        out_dir = Path(os.getenv("AGENT_DIAGNOSTICS_DIR", "traces"))
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            _emit_line(f"[agent-diag] Could not create diagnostics dir: {exc}")
            return None
        path = out_dir / f"{self.task}_diagnostics.json"
        payload = {
            "task": self.task,
            "model": self.model,
            "contextLimit": self.context_limit,
            "terminationReason": self.termination_reason,
            "elapsedSeconds": round(time.time() - self.started_at, 3),
            "notes": self.notes,
            "steps": [_step_public(step) for step in self.steps],
            "summary": _summarize(self),
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        _emit_line(f"[agent-diag] Wrote {path}")
        return path


def tool_signature(name: str, arguments: object) -> str:
    try:
        args = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    except TypeError:
        args = str(arguments)
    return f"{name}:{args}"


def estimate_messages_tokens(messages: list[dict], tools: list[dict] | None) -> tuple[int, int, int]:
    messages_json = json.dumps(messages, ensure_ascii=False, default=str)
    tools_json = json.dumps(tools or [], ensure_ascii=False, default=str)
    msg_tokens = estimate_tokens(messages_json)
    tool_tokens = estimate_tokens(tools_json)
    return msg_tokens, tool_tokens, msg_tokens + tool_tokens


def detect_truncation(
    *,
    context_limit: int,
    prompt_tokens: int | None,
    estimated_total: int | None,
    done_reason: str | None,
) -> tuple[bool, list[str]]:
    notes: list[str] = []
    suspected = False
    if prompt_tokens is not None and context_limit > 0:
        if prompt_tokens >= context_limit:
            suspected = True
            notes.append(
                f"prompt_tokens={prompt_tokens} equals/exceeds context_limit={context_limit}."
            )
        elif prompt_tokens >= int(context_limit * 0.95):
            suspected = True
            notes.append(
                f"prompt_tokens={prompt_tokens} is within 5% of context_limit={context_limit}."
            )
    if estimated_total is not None and context_limit > 0 and estimated_total > context_limit:
        suspected = True
        notes.append(
            f"estimated_total_input_tokens={estimated_total} exceeds context_limit={context_limit}."
        )
    if done_reason and str(done_reason).lower() in {"length", "max_tokens", "truncated"}:
        suspected = True
        notes.append(f"done_reason indicates truncation: {done_reason}.")
    return suspected, notes


def _summarize(diag: AgentDiagnostics) -> dict[str, Any]:
    tool_names: list[str] = []
    repeats: list[str] = []
    validation: list[str] = []
    parse_errors: list[str] = []
    max_prompt = 0
    for step in diag.steps:
        for call in step.parsed_tool_calls:
            tool_names.append(str(call.get("name") or ""))
        repeats.extend(step.repeated_tool_calls)
        validation.extend(step.army_validation_errors)
        parse_errors.extend(step.final_response_parsing_errors)
        if step.prompt_tokens is not None:
            max_prompt = max(max_prompt, step.prompt_tokens)
    return {
        "stepCount": len(diag.steps),
        "toolCallSequence": tool_names,
        "repeatedToolCallCount": len(repeats),
        "uniqueRepeatedSignatures": sorted(set(repeats)),
        "validationErrorCount": len(validation),
        "parseErrorCount": len(parse_errors),
        "maxPromptTokensObserved": max_prompt,
        "anyContextTruncationSuspected": any(s.context_truncation_suspected for s in diag.steps),
        "finalStepTermination": diag.steps[-1].termination_condition if diag.steps else None,
    }


def _step_public(step: StepDiagnostic) -> dict[str, Any]:
    return {
        "step": step.step,
        "llmDurationMs": step.llm_duration_ms,
        "promptTokens": step.prompt_tokens,
        "completionTokens": step.completion_tokens,
        "estimatedMessageTokens": step.estimated_message_tokens,
        "estimatedToolsTokens": step.estimated_tools_tokens,
        "estimatedTotalInputTokens": step.estimated_total_input_tokens,
        "contextLimit": step.context_limit,
        "contextTruncationSuspected": step.context_truncation_suspected,
        "truncationNotes": step.truncation_notes,
        "rawModelResponse": step.raw_model_response,
        "parsedToolCalls": step.parsed_tool_calls,
        "toolResults": step.tool_results,
        "repeatedToolCalls": step.repeated_tool_calls,
        "armyValidationErrors": step.army_validation_errors,
        "finalResponseParsingErrors": step.final_response_parsing_errors,
        "terminationCondition": step.termination_condition,
        "doneReason": step.done_reason,
        "messageCount": step.message_count,
    }


def _emit_step(diag: AgentDiagnostics, step: StepDiagnostic) -> None:
    header = (
        f"[agent-diag] step={step.step} "
        f"duration_ms={step.llm_duration_ms} "
        f"prompt_tokens={step.prompt_tokens} "
        f"completion_tokens={step.completion_tokens} "
        f"est_input_tokens={step.estimated_total_input_tokens} "
        f"ctx_limit={step.context_limit} "
        f"truncation={step.context_truncation_suspected} "
        f"messages={step.message_count} "
        f"term={step.termination_condition}"
    )
    _emit_line(header)
    if step.truncation_notes:
        _emit_line(f"[agent-diag]   truncation_notes={step.truncation_notes}")
    if step.parsed_tool_calls:
        _emit_line(f"[agent-diag]   tool_calls={_compact(step.parsed_tool_calls)}")
    if step.tool_results:
        _emit_line(f"[agent-diag]   tool_results={_compact(step.tool_results)}")
    if step.repeated_tool_calls:
        _emit_line(f"[agent-diag]   repeated_tool_calls={step.repeated_tool_calls}")
    if step.army_validation_errors:
        _emit_line(f"[agent-diag]   army_validation_errors={step.army_validation_errors}")
    if step.final_response_parsing_errors:
        _emit_line(f"[agent-diag]   parse_errors={step.final_response_parsing_errors}")
    if step.raw_model_response:
        raw = step.raw_model_response
        clipped = raw if len(raw) <= 1200 else raw[:1200] + "...[clipped]"
        _emit_line(f"[agent-diag]   raw_response={clipped!r}")


def _compact(value: Any, limit: int = 1500) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[:limit] + "...[clipped]"


def _emit_line(line: str) -> None:
    if not diagnostics_enabled():
        return
    print(line, file=sys.stderr, flush=True)
