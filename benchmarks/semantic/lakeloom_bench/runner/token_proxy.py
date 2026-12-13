"""A loopback proxy that keeps the agent's Lakeloom token fresh (FR-BEN-14).

Dev-realm tokens live five minutes, while an agent run lasts longer, and the agent's MCP
client sends a fixed ``Authorization`` header. So the agent talks to this proxy on
``127.0.0.1`` without a token. The proxy forwards every request to Lakeloom with a token
from :class:`~lakeloom_bench.runner.mcp_client.TokenSource`, which renews it a minute
before it expires.

The token never reaches the model or its CLI. Responses, including server-sent events,
are streamed through unchanged.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from lakeloom_bench.runner.mcp_client import Principal, TokenSource

__all__ = ["token_proxy"]

_HOP = {"host", "authorization", "content-length", "connection", "transfer-encoding"}
_HOP_OUT = {"content-length", "connection", "transfer-encoding", "content-encoding"}


def _app(
    upstream: str, tokens: TokenSource, who: Principal, client: httpx.AsyncClient
) -> Starlette:
    async def forward(request: Request) -> Response:
        token = await asyncio.to_thread(tokens.get, who)
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
        headers["Authorization"] = f"Bearer {token}"
        outbound = client.build_request(
            request.method,
            f"{upstream}/{request.path_params['path']}",
            params=request.query_params,
            headers=headers,
            content=await request.body(),
        )
        response = await client.send(outbound, stream=True)
        out_headers = {k: v for k, v in response.headers.items() if k.lower() not in _HOP_OUT}
        return StreamingResponse(
            response.aiter_bytes(),  # decoded, since content-encoding is dropped
            status_code=response.status_code,
            headers=out_headers,
            background=BackgroundTask(response.aclose),
        )

    methods = ["GET", "POST", "DELETE", "PUT", "PATCH"]
    return Starlette(routes=[Route("/{path:path}", forward, methods=methods)])


@contextlib.asynccontextmanager
async def token_proxy(
    upstream: str, tokens: TokenSource, who: Principal = "agent"
) -> AsyncIterator[str]:
    """Run the proxy for the duration of the block; yields its base URL."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(900, connect=15)) as client:
        config = uvicorn.Config(
            _app(upstream.rstrip("/"), tokens, who, client),
            host="127.0.0.1",
            port=0,
            log_level="warning",
            lifespan="off",
        )
        server = uvicorn.Server(config)
        task = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if task.done():
                    task.result()  # raises the startup error
                await asyncio.sleep(0.05)
            sockets: list[Any] = [s for srv in server.servers for s in srv.sockets]
            port = sockets[0].getsockname()[1]
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await task
