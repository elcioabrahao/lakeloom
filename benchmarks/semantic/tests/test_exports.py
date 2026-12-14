"""pull_exports follows export_model's pieces (Lakeloom finding 4 fix)."""

import json
from pathlib import Path
from typing import Any

from lakeloom_bench.runner.exports import pull_exports

DOC = "@prefix ex: <http://ex/> .\n" + "".join(f"ex:c{i} a ex:C .\n" for i in range(50))


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_raw(self, tool: str, args: dict[str, Any]) -> tuple[dict[str, Any], str]:
        self.calls.append((tool, args))
        if tool != "export_model":
            return {"content": {}}, "x"
        offset = int(args.get("offset", 0))
        end = offset + 100
        nxt = end if end < len(DOC) else None
        return {"offset": offset, "next_offset": nxt, "chars": len(DOC)}, DOC[offset:end]

    async def read_resource(self, uri: str) -> str:
        return "shapes"


async def test_export_model_pieces_are_concatenated(tmp_path: Path) -> None:
    client = FakeClient()
    await pull_exports(client, "m", "scan_1", tmp_path)  # type: ignore[arg-type]

    assert (tmp_path / "model.ttl").read_text(encoding="utf-8") == DOC
    offsets = [a.get("offset", 0) for t, a in client.calls if t == "export_model"]
    assert offsets[:3] == [0, 100, 200]
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    entry = next(e for e in index if e["file"] == "model.ttl")
    assert entry["args"] == {"model": "m", "format": "turtle"}
    assert entry["meta"]["pieces"] > 1
