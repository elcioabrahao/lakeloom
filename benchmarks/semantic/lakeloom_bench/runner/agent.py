"""Agent driver (FR-BEN-14): an LLM agent connected to Lakeloom over MCP.

:class:`AgentDriver` is the protocol; :class:`ClaudeAgentDriver` implements it on the
Claude Agent SDK for Python, which runs the Claude Code CLI as the agent loop.

The model API is configurable (:class:`AgentConfig`). The CLI talks the Anthropic Messages
API, so any endpoint that speaks it works:

- Anthropic itself (``ANTHROPIC_API_KEY``);
- OpenRouter (``base_url=https://openrouter.ai/api``, any of its models);
- a local LM Studio server (``base_url=http://localhost:1234``).

The key is read from the environment or a key file and only ever passed to the CLI's
environment; it is never logged or written to run metadata or reports (NFR-BEN-06).

**Isolation.** The agent has no built-in tools (no shell, no files), only the Lakeloom MCP
tools, auto-approved. Every other tool is denied. The CLI runs with an empty, private
configuration directory inside the run folder and loads no user or project settings. So
nothing from the operator's own Claude Code setup (memories, CLAUDE.md) reaches the model.

**Budgets.** These are enforced on the bench side and recorded:

- ``max_turns``, passed to the CLI, which counts conversation turns rather than tool
  calls, so it rarely binds;
- ``timeout_minutes``;
- ``max_cost_usd``, checked against the OpenRouter key's usage when the endpoint is
  OpenRouter, else against the SDK's own cost figure.
"""

import asyncio
import dataclasses
import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx

__all__ = [
    "SYSTEM_PROMPT_VERSION",
    "AgentConfig",
    "AgentDriver",
    "AgentOutcome",
    "AgentTask",
    "ClaudeAgentDriver",
    "continue_prompt",
    "openrouter_usage",
    "system_prompt",
]

SYSTEM_PROMPT_VERSION = "v1"
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
DOMAINS = {
    "omop": "an observational health database",
    "npd": "a petroleum regulator's fact database",
}

Status = Literal["completed", "max_turns", "timeout", "budget_exhausted", "error"]


def continue_prompt(version: str = SYSTEM_PROMPT_VERSION) -> str:
    """The reviewer's fixed message when the agent stopped while waiting for approval."""
    return (PROMPTS_DIR / f"agent_continue_{version}.md").read_text(encoding="utf-8").strip()


def system_prompt(dataset: str, version: str = SYSTEM_PROMPT_VERSION) -> str:
    template = (PROMPTS_DIR / f"agent_system_{version}.md").read_text(encoding="utf-8")
    return template.replace("{domain}", DOMAINS[dataset]).strip()


@dataclass(frozen=True)
class AgentConfig:
    model: str
    base_url: str | None = None  # None: Anthropic's API
    key_env: str = "OPENROUTER_API_KEY"
    key_file: Path | None = None
    max_turns: int = 80
    timeout_minutes: float = 30
    max_cost_usd: float = 0.75
    max_rounds: int = 3  # agent sessions resumed after the reviewer approved its work

    def key(self) -> str:
        value = os.environ.get(self.key_env, "").strip()
        if not value and self.key_file is not None and self.key_file.expanduser().exists():
            value = self.key_file.expanduser().read_text(encoding="utf-8").strip()
        if not value:
            where = f"${self.key_env}" + (f" or {self.key_file}" if self.key_file else "")
            raise RuntimeError(f"no API key for the agent model: set {where}")
        return value

    @property
    def is_openrouter(self) -> bool:
        return bool(self.base_url) and "openrouter.ai" in str(self.base_url)

    def public(self) -> dict[str, Any]:
        """What run metadata may record: everything but the key."""
        return {
            "model": self.model,
            "base_url": self.base_url,
            "max_turns": self.max_turns,
            "timeout_minutes": self.timeout_minutes,
            "max_cost_usd": self.max_cost_usd,
            "max_rounds": self.max_rounds,
            "system_prompt_version": SYSTEM_PROMPT_VERSION,
        }


@dataclass(frozen=True)
class AgentTask:
    system_prompt: str
    prompt: str
    mcp_url: str  # the token proxy's /mcp
    workdir: Path
    resume: str | None = None  # session id of the round to continue


@dataclass
class AgentOutcome:
    status: Status
    turns: int = 0  # assistant messages (the CLI's own count when it reports one)
    seconds: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict[str, Any])
    sdk_cost_usd: float | None = None
    billed_cost_usd: float | None = None  # from the provider (OpenRouter key usage)
    result: str | None = None
    error: str | None = None
    tool_calls: dict[str, int] = field(default_factory=dict[str, int])
    transcript: str = "transcript.jsonl"
    session_id: str | None = None
    rounds: int = 1

    def absorb(self, other: "AgentOutcome") -> None:
        """Add a later round's figures to this outcome (status: the later round's)."""
        self.status = other.status
        self.turns += other.turns
        self.seconds = round(self.seconds + other.seconds, 1)
        for key, value in other.usage.items():
            if isinstance(value, int | float) and not isinstance(value, bool):
                self.usage[key] = self.usage.get(key, 0) + value
        if other.sdk_cost_usd is not None:
            self.sdk_cost_usd = (self.sdk_cost_usd or 0) + other.sdk_cost_usd
        self.result = other.result or self.result
        self.error = other.error
        for tool, count in other.tool_calls.items():
            self.tool_calls[tool] = self.tool_calls.get(tool, 0) + count
        self.session_id = other.session_id or self.session_id
        self.rounds += 1


class AgentDriver(Protocol):
    name: str

    async def run(self, task: AgentTask) -> AgentOutcome: ...


async def openrouter_usage(key: str) -> float | None:
    """Credits the OpenRouter key has used so far (USD), or None if unknown."""
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            response = await http.get(
                "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
            )
        return float(response.json()["data"]["usage"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return None


def _jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        out = {k: _jsonable(v) for k, v in dataclasses.asdict(value).items()}
        out["_type"] = type(value).__name__
        return out
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return repr(value)


QueryFn = Callable[..., Any]


@dataclass
class ClaudeAgentDriver:
    config: AgentConfig
    name: str = "claude-agent-sdk"
    # Injected in tests; default: claude_agent_sdk.query
    query: QueryFn | None = None
    on_message: Callable[[dict[str, Any]], Awaitable[None]] | None = None
    # Updated while the agent runs, so a run stopped by a guard keeps its counts.
    live: AgentOutcome = field(default_factory=lambda: AgentOutcome(status="error"))

    def _options(self, task: AgentTask) -> Any:
        from claude_agent_sdk import ClaudeAgentOptions

        home = task.workdir / "agent-home"
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        key = self.config.key()
        env = {
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "DISABLE_TELEMETRY": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_AUTOUPDATER": "1",
            # Every model alias the CLI may use maps to the configured model.
            "ANTHROPIC_MODEL": self.config.model,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": self.config.model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": self.config.model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": self.config.model,
            "ANTHROPIC_SMALL_FAST_MODEL": self.config.model,
            "CLAUDE_CODE_SUBAGENT_MODEL": self.config.model,
        }
        if self.config.base_url:
            env["ANTHROPIC_BASE_URL"] = self.config.base_url
            env["ANTHROPIC_AUTH_TOKEN"] = key
            env["ANTHROPIC_API_KEY"] = ""
        else:
            env["ANTHROPIC_API_KEY"] = key
        return ClaudeAgentOptions(
            system_prompt=task.system_prompt,
            model=self.config.model,
            mcp_servers={"lakeloom": {"type": "http", "url": task.mcp_url}},
            strict_mcp_config=True,
            tools=[],
            allowed_tools=["mcp__lakeloom"],
            permission_mode="dontAsk",
            setting_sources=[],
            max_turns=self.config.max_turns,
            cwd=str(task.workdir),
            env=env,
            resume=task.resume,
        )

    async def run(self, task: AgentTask) -> AgentOutcome:
        query = self.query
        if query is None:
            from claude_agent_sdk import query as sdk_query

            query = sdk_query
        task.workdir.mkdir(parents=True, exist_ok=True)
        transcript = task.workdir / "transcript.jsonl"
        outcome = self.live = AgentOutcome(status="error")
        started = time.monotonic()
        with transcript.open("a" if task.resume else "w", encoding="utf-8") as out:
            if not task.resume:
                out.write(json.dumps({"_type": "SystemPrompt", "text": task.system_prompt}) + "\n")
            out.write(json.dumps({"_type": "TaskPrompt", "text": task.prompt}) + "\n")
            try:
                async for message in query(prompt=task.prompt, options=self._options(task)):
                    record = _jsonable(message)
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                    out.flush()
                    outcome.seconds = round(time.monotonic() - started, 1)
                    if isinstance(record, dict) and record.get("_type") == "AssistantMessage":
                        outcome.turns += 1
                    for block in (record.get("content") or []) if isinstance(record, dict) else []:
                        if isinstance(block, dict) and "name" in block and "input" in block:
                            tool = str(block["name"]).removeprefix("mcp__lakeloom__")
                            outcome.tool_calls[tool] = outcome.tool_calls.get(tool, 0) + 1
                    if self.on_message is not None:
                        await self.on_message(record)
                    if isinstance(record, dict) and record.get("session_id"):
                        outcome.session_id = str(record["session_id"])
                    if isinstance(record, dict) and record.get("_type") == "ResultMessage":
                        outcome.turns = int(record.get("num_turns") or outcome.turns)
                        outcome.usage = dict(record.get("usage") or {})
                        outcome.sdk_cost_usd = record.get("total_cost_usd")
                        outcome.result = record.get("result")
                        subtype = str(record.get("subtype") or "")
                        if subtype == "success" and not record.get("is_error"):
                            outcome.status = "completed"
                        elif "max_turns" in subtype:
                            outcome.status = "max_turns"
                        else:
                            outcome.status = "error"
                            outcome.error = "; ".join(record.get("errors") or []) or subtype
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # the CLI or the API failed: recorded, not raised
                outcome.status = "error"
                outcome.error = f"{type(exc).__name__}: {str(exc)[:1000]}"
        outcome.seconds = round(time.monotonic() - started, 1)
        return outcome
