"""Agent mode pieces without a model or a stack (FR-BEN-07, FR-BEN-13, FR-BEN-14; B4)."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from lakeloom_bench.gold.model import GoldFile, GoldTrack, Scope, SourceRef, Term
from lakeloom_bench.leakage import check_agent_prompts, check_transcript, gold_fingerprints
from lakeloom_bench.profiles import load_profile
from lakeloom_bench.runner.agent import AgentConfig, AgentTask, ClaudeAgentDriver, system_prompt
from lakeloom_bench.runner.agent_run import pending_proposals
from lakeloom_bench.runner.mcp_client import TokenSource
from lakeloom_bench.runner.token_proxy import token_proxy

DEFINITION = "This table serves as the central identity management for all Persons in the database."

GOLD = GoldFile(
    gold_version="t",
    dataset="omop",
    sources=[SourceRef(artefact="a", sha256="0" * 64)],
    tracks={
        "schema": GoldTrack(
            scope=Scope(stages=["vocabulary"]),
            terms=[
                Term(id="t:person", pref_label="person", definition=DEFINITION, source="s"),
                Term(id="t:visit", pref_label="visit occurrence", source="s"),
            ],
        )
    },
)


# --- prompts and transcripts (FR-BEN-07) -------------------------------------------------


def test_system_prompt_is_versioned_and_neutral() -> None:
    text = system_prompt("omop")
    assert "an observational health database" in text
    assert "{domain}" not in text
    assert check_agent_prompts({"system": system_prompt("omop")}, GOLD) == []
    assert "petroleum" in system_prompt("npd")


def test_fr_ben_07_agent_prompts_reject_gold_content() -> None:
    marks = gold_fingerprints(GOLD)
    assert marks["labels"] == {"visit occurrence"}  # single words are not fingerprints
    found = check_agent_prompts(
        {
            "ok": "Bootstrap omop_l2.cdm.visit_occurrence and the person table.",
            "bad label": "Model each Visit Occurrence.",
            "bad definition": "Hint: " + DEFINITION,
        },
        GOLD,
    )
    assert {v.where for v in found} == {"bad label", "bad definition"}


def test_fr_ben_07_transcript_leakage_by_origin() -> None:
    lines: list[dict[str, Any]] = [
        {"_type": "SystemPrompt", "text": "neutral"},
        {"_type": "UserMessage", "content": [{"tool_use_id": "1", "content": DEFINITION}]},
        {"_type": "AssistantMessage", "content": [{"text": DEFINITION}]},
    ]
    at_l2 = check_transcript(lines, GOLD, frozenset({DEFINITION}))
    assert at_l2["ok"] and at_l2["definitions_from_lake"] == 1
    assert at_l2["definitions_from_model_knowledge"] == 0  # it came from a tool first
    at_l0 = check_transcript(lines, GOLD, frozenset())  # no lake comments at L0
    assert not at_l0["ok"] and len(at_l0["leaks"]) == 1
    prior = check_transcript(
        [{"_type": "AssistantMessage", "content": [{"text": DEFINITION}]}], GOLD, frozenset()
    )
    assert prior["ok"] and prior["definitions_from_model_knowledge"] == 1
    leak = check_transcript([{"_type": "TaskPrompt", "text": DEFINITION}], GOLD, frozenset())
    assert not leak["ok"]


# --- reviewer sweep (FR-BEN-13) ----------------------------------------------------------


def test_pending_proposals_found_anywhere() -> None:
    listing = {
        "models": [
            {"data_products": [{"proposals": [{"id": "prop_B"}, {"id": "prop_A"}]}]},
            {"id": "not-a-proposal", "nested": [{"id": "prop_B"}]},
        ]
    }
    assert pending_proposals(listing) == ["prop_A", "prop_B"]


# --- configuration -------------------------------------------------------------------------


def test_agent_profile_and_key_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = load_profile("agent")
    assert profile.modes == ["agent"] and profile.repetitions["agent"] == 3
    config = profile.agent.config()
    assert config.model == "anthropic/claude-haiku-5.5" and config.is_openrouter
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    missing = AgentConfig(model="m", key_file=tmp_path / "none.key")
    with pytest.raises(RuntimeError, match="no API key"):
        missing.key()
    keyfile = tmp_path / "k"
    keyfile.write_text("sk-or-secret\n", encoding="utf-8")
    config = AgentConfig(model="m", base_url="https://openrouter.ai/api", key_file=keyfile)
    assert config.key() == "sk-or-secret"
    assert "sk-or-secret" not in json.dumps(config.public())  # never in metadata


# --- driver with a fake SDK ----------------------------------------------------------------


@dataclass
class AssistantMessage:
    content: list[dict[str, Any]]


@dataclass
class UserMessage:
    content: list[dict[str, Any]]


@dataclass
class ResultMessage:
    subtype: str
    num_turns: int
    is_error: bool = False
    usage: dict[str, Any] = field(default_factory=dict[str, Any])
    total_cost_usd: float | None = None
    result: str | None = None
    errors: list[str] | None = None


def _fake_query(messages: list[Any], seen: dict[str, Any]) -> Any:
    async def query(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        seen["prompt"] = prompt
        seen["options"] = options
        for message in messages:
            yield message

    return query


async def test_fr_ben_14_driver_records_transcript_and_outcome(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    messages = [
        AssistantMessage([{"name": "mcp__lakeloom__list_tables", "input": {"source": "s"}}]),
        UserMessage([{"tool_use_id": "1", "content": "ok"}]),
        AssistantMessage([{"name": "mcp__lakeloom__scan_lake_source", "input": {}}]),
        ResultMessage("success", 3, usage={"input_tokens": 10, "output_tokens": 2}, result="done"),
    ]
    keyfile = tmp_path / "k"
    keyfile.write_text("sk-or-test", encoding="utf-8")
    config = AgentConfig(
        model="anthropic/claude-haiku-5.5", base_url="https://openrouter.ai/api", key_file=keyfile
    )
    driver = ClaudeAgentDriver(config, query=_fake_query(messages, seen))
    outcome = await driver.run(
        AgentTask("system text", "task text", "http://127.0.0.1:1/mcp", tmp_path / "agent")
    )
    assert (outcome.status, outcome.turns, outcome.result) == ("completed", 3, "done")
    assert outcome.tool_calls == {"list_tables": 1, "scan_lake_source": 1}
    assert outcome.usage == {"input_tokens": 10, "output_tokens": 2}
    lines = (tmp_path / "agent" / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0]) == {"_type": "SystemPrompt", "text": "system text"}
    assert json.loads(lines[-1])["_type"] == "ResultMessage"
    options = seen["options"]
    assert options.tools == [] and options.allowed_tools == ["mcp__lakeloom"]
    assert options.permission_mode == "dontAsk" and options.setting_sources == []
    assert options.mcp_servers == {"lakeloom": {"type": "http", "url": "http://127.0.0.1:1/mcp"}}
    env = options.env
    assert env["ANTHROPIC_BASE_URL"] == "https://openrouter.ai/api"
    assert env["ANTHROPIC_AUTH_TOKEN"] == "sk-or-test"  # noqa: S105 - a test value
    assert env["CLAUDE_CONFIG_DIR"].startswith(str(tmp_path))  # isolated from the operator
    assert "sk-or-test" not in "\n".join(lines)  # the key is never in the transcript


async def test_fr_ben_14_driver_maps_max_turns_and_errors(tmp_path: Path) -> None:
    keyfile = tmp_path / "k"
    keyfile.write_text("x", encoding="utf-8")
    config = AgentConfig(model="m", key_env="NO_SUCH_ENV_VAR", key_file=keyfile)
    stopped = ClaudeAgentDriver(
        config, query=_fake_query([ResultMessage("error_max_turns", 80, is_error=True)], {})
    )
    task = AgentTask("s", "p", "http://x/mcp", tmp_path / "a")
    assert (await stopped.run(task)).status == "max_turns"

    def broken(*, prompt: str, options: Any) -> Any:
        raise ConnectionError("API down")

    failed = await ClaudeAgentDriver(config, query=broken).run(task)
    assert failed.status == "error" and failed.error is not None and "API down" in failed.error


# --- token proxy (FR-BEN-14) ---------------------------------------------------------------


class _FixedTokens(TokenSource):
    def get(self, who: Any) -> str:
        return f"fresh-{who}"


async def test_fr_ben_14_proxy_injects_fresh_token() -> None:
    async def echo(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "auth": request.headers.get("authorization"),
                "path": request.url.path,
                "body": (await request.body()).decode(),
            }
        )

    upstream = uvicorn.Server(
        uvicorn.Config(
            Starlette(routes=[Route("/{p:path}", echo, methods=["GET", "POST"])]),
            host="127.0.0.1",
            port=0,
            log_level="warning",
            lifespan="off",
        )
    )
    serving = asyncio.create_task(upstream.serve())
    while not upstream.started:  # noqa: ASYNC110 - uvicorn exposes a flag, not an event
        await asyncio.sleep(0.02)
    port = upstream.servers[0].sockets[0].getsockname()[1]
    try:
        async with token_proxy(f"http://127.0.0.1:{port}", _FixedTokens("unused")) as base:
            async with httpx.AsyncClient() as http:
                response = await http.post(
                    f"{base}/mcp", content=b"hello", headers={"Authorization": "Bearer stale"}
                )
        assert response.json() == {"auth": "Bearer fresh-agent", "path": "/mcp", "body": "hello"}
    finally:
        upstream.should_exit = True
        await serving


def test_rounds_add_up() -> None:
    from lakeloom_bench.runner.agent import AgentOutcome, continue_prompt

    first = AgentOutcome(
        status="completed",
        turns=10,
        seconds=5.0,
        usage={"input_tokens": 3, "service_tier": "x"},
        tool_calls={"scan_lake_source": 1},
        session_id="s1",
    )
    second = AgentOutcome(
        status="max_turns",
        turns=4,
        seconds=2.5,
        usage={"input_tokens": 2, "output_tokens": 9},
        tool_calls={"scan_lake_source": 2, "propose_add_hierarchy": 1},
        session_id="s1",
    )
    first.absorb(second)
    assert (first.status, first.turns, first.seconds, first.rounds) == ("max_turns", 14, 7.5, 2)
    assert first.usage == {"input_tokens": 5, "service_tier": "x", "output_tokens": 9}
    assert first.tool_calls == {"scan_lake_source": 3, "propose_add_hierarchy": 1}
    assert "approved" in continue_prompt()


@dataclass
class SystemMessage:
    subtype: str
    session_id: str


async def test_fr_ben_14_resume_appends_and_keeps_session(tmp_path: Path) -> None:
    keyfile = tmp_path / "k"
    keyfile.write_text("x", encoding="utf-8")
    config = AgentConfig(model="m", key_env="NO_SUCH_ENV_VAR", key_file=keyfile)
    seen: dict[str, Any] = {}
    first = ClaudeAgentDriver(
        config,
        query=_fake_query([SystemMessage("init", "sess-1"), ResultMessage("success", 1)], seen),
    )
    out = await first.run(AgentTask("sys", "task", "http://x/mcp", tmp_path / "a"))
    assert out.session_id == "sess-1" and seen["options"].resume is None
    second = ClaudeAgentDriver(config, query=_fake_query([ResultMessage("success", 1)], seen))
    await second.run(AgentTask("sys", "go on", "http://x/mcp", tmp_path / "a", resume="sess-1"))
    assert seen["options"].resume == "sess-1"
    kinds = [
        json.loads(line)["_type"]
        for line in (tmp_path / "a" / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    # One system prompt, then each round's task prompt and messages.
    assert kinds == [
        "SystemPrompt",
        "TaskPrompt",
        "SystemMessage",
        "ResultMessage",
        "TaskPrompt",
        "ResultMessage",
    ]
