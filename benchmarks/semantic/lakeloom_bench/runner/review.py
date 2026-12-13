"""Approve proposals as the dev stack's human reviewer (FR-BEN-13, spec Q6).

The agent never reviews: :func:`review` signs in as ``alice`` (see ``mcp_client``), previews
the decision and confirms it, exactly as a person would through ``review_proposal``.

Policy ``approve_all`` (default) approves every proposal that was created, because a
proposal with an invalid operation is refused when it is created; warnings are counted,
never blocking (spec Q6). Policy ``reject_on_warnings`` rejects proposals that carry
warnings, for experiments. Every decision, and every failure to apply one, is recorded and
reported: the report states that approvals were automatic.
"""

from dataclasses import dataclass
from typing import Literal

from lakeloom_bench.runner.mcp_client import LakeloomClient, ToolError

__all__ = ["Policy", "ReviewRecord", "review"]

Policy = Literal["approve_all", "reject_on_warnings"]


@dataclass
class ReviewRecord:
    proposal_id: str
    decision: str  # approve | reject
    outcome: str  # applied | rejected | error:<code>
    operations: int
    warnings: int
    message: str | None = None


async def review(
    client: LakeloomClient, proposal: dict[str, object], policy: Policy = "approve_all"
) -> ReviewRecord:
    pid = str(proposal["id"])
    parts = proposal.get("parts") or []
    operations = sum(len(p.get("operations") or []) for p in parts)  # type: ignore[union-attr]
    warnings = len(proposal.get("warnings") or [])  # type: ignore[arg-type]
    decision = "reject" if policy == "reject_on_warnings" and warnings else "approve"
    args: dict[str, object] = {"proposal_id": pid, "decision": decision}
    if decision == "reject":
        args["reason"] = f"benchmark policy {policy}: {warnings} warnings"
    try:
        out = await client.confirm("review_proposal", args, who="reviewer")
    except ToolError as exc:
        return ReviewRecord(pid, decision, f"error:{exc.code}", operations, warnings, exc.message)
    status = (out.get("proposal") or {}).get("status") or (
        "applied" if decision == "approve" else "rejected"
    )
    return ReviewRecord(pid, decision, str(status), operations, warnings)
