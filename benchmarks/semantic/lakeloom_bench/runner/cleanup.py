"""Remove a bench model completely (NFR-BEN-02): its proposals, change sets, ontology and
glossary. Only models whose slug starts with ``bench_`` are ever touched.

Lakeloom has no tool to delete a model, so this goes to OpenMetadata directly as its dev
admin, like the contract tests' teardown:

1. find every ontology change set of the model (its glossary or ontology reference names
   the model) and the Lakeloom proposals they belong to (``lakeloom-<proposal id>-<n>``);
2. discard those proposals in Lakeloom (``discard_proposal``; applied or already discarded
   ones refuse, which is fine), so none is left pending;
3. hard-delete the change sets, then the ontology and the glossary (recursively).

Realization tags on lake tables go with the glossary terms.
"""

import re
from typing import Any

import httpx

from lakeloom_bench.runner.mcp_client import LakeloomClient, ToolError

__all__ = ["BENCH_PREFIX", "delete_model", "list_bench_models"]

BENCH_PREFIX = "bench_"
_PROPOSAL = re.compile(r"^lakeloom-(prop_[0-9A-Z]+)-\d+(?:-native)?$")


def _check(slug: str) -> None:
    if not slug.startswith(BENCH_PREFIX):
        raise ValueError(
            f"refusing to delete {slug!r}: only {BENCH_PREFIX}* models are bench models"
        )


def _belongs(change_set: dict[str, Any], slug: str) -> bool:
    names = {g.get("name") for g in change_set.get("glossaries") or []}
    ontology = change_set.get("ontology") or {}
    return slug in names or ontology.get("name") == slug


def _change_sets(om: httpx.Client, slug: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    after: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": 200, "include": "all"}
        if after:
            params["after"] = after
        page = om.get("/api/v1/ontologyChangeSets", params=params)
        page.raise_for_status()
        body = page.json()
        found.extend(cs for cs in body.get("data", []) if _belongs(cs, slug))
        after = (body.get("paging") or {}).get("after")
        if not after:
            return found


def list_bench_models(om_url: str, om_token: str) -> list[str]:
    headers = {"Authorization": f"Bearer {om_token}"}
    with httpx.Client(base_url=om_url, headers=headers, timeout=60) as om:
        response = om.get("/api/v1/glossaries", params={"limit": 1000})
        response.raise_for_status()
        names = [str(g["name"]) for g in response.json().get("data", [])]
    return sorted(n for n in names if n.startswith(BENCH_PREFIX))


async def delete_model(client: LakeloomClient, om_url: str, slug: str) -> dict[str, int]:
    """Delete everything of ``slug``; return counts of what was removed."""
    _check(slug)
    headers = {"Authorization": f"Bearer {client.tokens.get('om_admin')}"}
    with httpx.Client(base_url=om_url, headers=headers, timeout=120) as om:
        change_sets = _change_sets(om, slug)
    proposals = sorted(
        {m[1] for cs in change_sets if (m := _PROPOSAL.match(str(cs.get("name", ""))))}
    )
    discarded = 0
    for pid in proposals:
        try:
            await client.confirm("discard_proposal", {"proposal_id": pid})
            discarded += 1
        except ToolError:
            pass  # applied, rejected or already discarded
    removed = 0
    async with httpx.AsyncClient(base_url=om_url, headers=headers, timeout=120) as om:
        for cs in change_sets:
            await om.delete(f"/api/v1/ontologyChangeSets/{cs['id']}", params={"hardDelete": "true"})
        for kind in ("ontologies", "glossaries"):
            response = await om.delete(
                f"/api/v1/{kind}/name/{slug}", params={"hardDelete": "true", "recursive": "true"}
            )
            removed += response.status_code == 200
    return {"change_sets": len(change_sets), "proposals_discarded": discarded, "entities": removed}
