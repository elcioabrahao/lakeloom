"""Talk to Lakeloom over MCP as the dev stack's principals (FR-BEN-12, FR-BEN-13).

Principals (all DEV ONLY, public dev credentials of the compose realm):

- ``agent``: Keycloak client ``lakeloom-admin-agent`` (read, propose, admin, plus the optional
  ``lakeloom:publish`` for releases). It creates the bench models and drives every tool
  except reviews.
- ``reviewer``: the human ``alice`` (group ``ontology-reviewers``), signed in with the
  password grant of client ``lakeloom-dev-cli``, exactly as the M2b contract tests do. Only
  she approves proposals, so FR-REV-01 (humans review) still holds.
- ``om_admin``: OpenMetadata's admin ``om-admin`` with the OM audience, used only by
  ``lakeloom-bench clean`` to delete bench models.

Tokens are renewed whenever less than 270 s of their life is left (so a long call never
outlives its token) and are never logged. Each call opens its
own Streamable HTTP session; the client records every call (tool, seconds, outcome) for the
operational metrics (spec §7).
"""

import base64
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

__all__ = ["CallRecord", "LakeloomClient", "Principal", "TokenSource", "ToolError"]

Principal = Literal["agent", "reviewer", "om_admin"]

# The MCP SDK's default limit is 1 MiB per server-sent event; Lakeloom returns whole
# exports in one response, and NPD's exceed it (ADR 0019, finding 4). The bench talks only
# to the local dev stack, so it allows more.
MAX_EVENT_BYTES = 64 * 1024 * 1024
MIN_TOKEN_SECONDS = 270

_GRANTS: dict[Principal, dict[str, str]] = {
    "agent": {
        "grant_type": "client_credentials",
        "client_id": "lakeloom-admin-agent",
        "client_secret": "dev-admin-secret",  # DEV ONLY
        # Optional scope for create_release (stage 6). Never lakeloom:review: agents don't review.
        "scope": "lakeloom:publish",
    },
    "reviewer": {
        "grant_type": "password",
        "client_id": "lakeloom-dev-cli",
        "username": "alice",
        "password": "alice",  # DEV ONLY: realm users have password = username
        "scope": "openid lakeloom:read",
    },
    "om_admin": {
        "grant_type": "password",
        "client_id": "lakeloom-dev-cli",
        "username": "om-admin",
        "password": "om-admin",  # DEV ONLY
        "scope": "openid openmetadata-audience",
    },
}


class ToolError(Exception):
    """A tool returned ``isError``; ``code`` is the FR-AGT-05 error code."""

    def __init__(self, tool: str, code: str, message: str, hint: str | None = None) -> None:
        self.tool = tool
        self.code = code
        self.message = message
        self.hint = hint
        super().__init__(f"{tool}: {code}: {message}" + (f" (hint: {hint})" if hint else ""))


@dataclass
class CallRecord:
    tool: str
    principal: Principal
    seconds: float
    outcome: str  # "ok" or the error code


def _expiry(token: str) -> float:
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return float(claims.get("exp", 0))


@dataclass
class TokenSource:
    token_url: str
    _cache: dict[Principal, tuple[str, float]] = field(
        default_factory=dict[Principal, tuple[str, float]]
    )

    def get(self, who: Principal) -> str:
        cached = self._cache.get(who)
        # A call's session keeps using its token until the call ends (final requests and the
        # session DELETE), and an approval can take minutes: renew unless most of the
        # 5-minute dev lifetime is left.
        if cached is not None and cached[1] - time.time() > MIN_TOKEN_SECONDS:
            return cached[0]
        try:
            response = httpx.post(self.token_url, data=_GRANTS[who], timeout=15)
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Keycloak not reachable at {self.token_url}: {exc!r}") from None
        if response.status_code != 200:
            # Only the OAuth error code: a 200 body would hold the token.
            code = response.json().get("error") if response.content else None
            raise RuntimeError(
                f"token request for {who} failed: HTTP {response.status_code} {code}"
            )
        token = str(response.json()["access_token"])
        self._cache[who] = (token, _expiry(token))
        return token


@dataclass
class LakeloomClient:
    url: str
    tokens: TokenSource
    calls: list[CallRecord] = field(default_factory=list[CallRecord])
    timeout: float = 900

    @asynccontextmanager
    async def _session(self, who: Principal) -> AsyncIterator[ClientSession]:
        headers = {"Authorization": f"Bearer {self.tokens.get(who)}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=self.timeout) as http,
            streamable_http_client(
                f"{self.url}/mcp", http_client=http, max_sse_event_size=MAX_EVENT_BYTES
            ) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield session

    async def call_raw(
        self, tool: str, args: dict[str, Any], *, who: Principal = "agent"
    ) -> tuple[dict[str, Any], str]:
        """``(structured content, text content)``; raises :class:`ToolError` on ``isError``."""
        started = time.monotonic()
        async with self._session(who) as session:
            result = await session.call_tool(tool, args, read_timeout_seconds=self.timeout)
        seconds = time.monotonic() - started
        content = dict(result.structured_content or {})
        text = "\n".join(str(getattr(c, "text", "")) for c in result.content)
        if result.is_error:
            error = content.get("error") or {}
            code = str(error.get("code") or "error")
            self.calls.append(CallRecord(tool, who, seconds, code))
            raise ToolError(tool, code, str(error.get("message") or text[:500]), error.get("hint"))
        self.calls.append(CallRecord(tool, who, seconds, "ok"))
        return content, text

    async def call(
        self, tool: str, args: dict[str, Any], *, who: Principal = "agent"
    ) -> dict[str, Any]:
        content, _ = await self.call_raw(tool, args, who=who)
        return content

    async def confirm(
        self, tool: str, args: dict[str, Any], *, who: Principal = "agent"
    ) -> dict[str, Any]:
        """Two-step tools (FR-AGT-03): dry run, then the same call with its confirm token."""
        preview = await self.call(tool, args, who=who)
        # Most tools return the token at the top level; create_release nests it in `preview`.
        token = preview.get("confirm_token") or (preview.get("preview") or {}).get("confirm_token")
        if not token:
            return preview
        return await self.call(tool, {**args, "confirm_token": token}, who=who)

    async def read_resource(self, uri: str, *, who: Principal = "agent") -> str:
        """Text of an MCP resource, e.g. ``lakeloom://models/<slug>/shapes.ttl``."""
        started = time.monotonic()
        async with self._session(who) as session:
            result = await session.read_resource(uri)  # type: ignore[arg-type]
        self.calls.append(
            CallRecord(
                f"resource:{uri.split('/')[-1].split('?')[0]}",
                who,
                time.monotonic() - started,
                "ok",
            )
        )
        return "".join(str(getattr(c, "text", "")) for c in result.contents)

    async def surface(self) -> dict[str, Any]:
        """``tools/list``, ``prompts/list`` and ``get_server_info`` (FR-BEN-12)."""
        async with self._session("agent") as session:
            tools = (await session.list_tools()).tools
            prompts = (await session.list_prompts()).prompts
        info = await self.call("get_server_info", {})
        return {
            "tools": sorted(t.name for t in tools),
            "prompts": sorted(p.name for p in prompts),
            "server_info": info,
        }
