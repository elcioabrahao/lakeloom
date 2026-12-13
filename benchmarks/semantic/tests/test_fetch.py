"""Manifest and fetch (FR-BEN-01, FR-BEN-02) with a mocked HTTP transport."""

import hashlib
import json
import re
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from lakeloom_bench.cli import app
from lakeloom_bench.datasets.manifest import Manifest, load_manifest
from lakeloom_bench.fetch import ChecksumMismatchError, FetchError, fetch_dataset

PAYLOAD = b"person_id,year_of_birth\n1,1970\n"
SHA = hashlib.sha256(PAYLOAD).hexdigest()


def _manifest(sha: str = SHA, url: str = "https://example.test/a/person.csv") -> Manifest:
    return Manifest.model_validate(
        {
            "schema_version": 1,
            "datasets": {
                "toy": {
                    "title": "Toy",
                    "artefacts": [
                        {
                            "id": "person",
                            "description": "persons",
                            "url": url,
                            "version": "v1",
                            "sha256": sha,
                            "size": len(PAYLOAD),
                            "licence": "CC0-1.0",
                            "retrieved": "2026-12-13",
                            "path": "toy/person.csv",
                        }
                    ],
                }
            },
        }
    )


def _client(calls: list[str], body: bytes = PAYLOAD, status: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fr_ben_02_committed_manifest_pins_every_artefact_to_a_commit() -> None:
    manifest = load_manifest()
    assert set(manifest.datasets) == {"omop", "npd"}
    for entry in manifest.datasets.values():
        for artefact in entry.artefacts:
            # A 40-hex commit in the URL: never a branch or a movable tag (NFR-BEN-01).
            assert re.search(r"/[0-9a-f]{40}/", artefact.url), artefact.id
            assert artefact.licence.strip(), artefact.id
    npd = manifest.dataset("npd")
    assert sum(a.id.startswith("npd_query_") for a in npd.artefacts) == 31


def test_fr_ben_02_manifest_rejects_paths_outside_the_cache() -> None:
    raw = _manifest().model_dump(mode="json")
    raw["datasets"]["toy"]["artefacts"][0]["path"] = "../escape.csv"
    with pytest.raises(ValidationError, match="inside the cache"):
        Manifest.model_validate(raw)


def test_fr_ben_02_manifest_rejects_duplicate_ids() -> None:
    raw = _manifest().model_dump(mode="json")
    twin = dict(raw["datasets"]["toy"]["artefacts"][0], path="toy/other.csv")
    raw["datasets"]["toy"]["artefacts"].append(twin)
    with pytest.raises(ValidationError, match="duplicate artefact id"):
        Manifest.model_validate(raw)


def test_fr_ben_01_downloads_verifies_then_skips_cached(tmp_path: Path) -> None:
    calls: list[str] = []
    with _client(calls) as client:
        first = fetch_dataset(_manifest(), "toy", tmp_path, client=client)
        second = fetch_dataset(_manifest(), "toy", tmp_path, client=client)
    assert [r.status for r in first] == ["downloaded"]
    assert [r.status for r in second] == ["cached"]
    assert len(calls) == 1
    assert (tmp_path / "toy/person.csv").read_bytes() == PAYLOAD
    provenance = json.loads((tmp_path / "toy/provenance.json").read_text(encoding="utf-8"))
    assert provenance["artefacts"][0]["licence"] == "CC0-1.0"
    assert provenance["artefacts"][0]["sha256"] == SHA


def test_fr_ben_01_download_with_wrong_checksum_leaves_nothing(tmp_path: Path) -> None:
    with _client([], body=b"tampered") as client, pytest.raises(ChecksumMismatchError) as err:
        fetch_dataset(_manifest(), "toy", tmp_path, client=client)
    assert SHA in str(err.value)
    assert hashlib.sha256(b"tampered").hexdigest() in str(err.value)
    assert list((tmp_path / "toy").iterdir()) == []


def test_fr_ben_01_cached_file_with_wrong_checksum_fails_clearly(tmp_path: Path) -> None:
    target = tmp_path / "toy/person.csv"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"stale")
    calls: list[str] = []
    with _client(calls) as client, pytest.raises(ChecksumMismatchError, match="Delete"):
        fetch_dataset(_manifest(), "toy", tmp_path, client=client)
    assert calls == []
    assert target.read_bytes() == b"stale"


def test_fr_ben_01_http_error_is_reported(tmp_path: Path) -> None:
    with _client([], status=404) as client, pytest.raises(FetchError, match="HTTP 404"):
        fetch_dataset(_manifest(), "toy", tmp_path, client=client)
    assert not (tmp_path / "toy/person.csv.part").exists()


def test_fr_ben_01_unknown_dataset_names_the_known_ones(tmp_path: Path) -> None:
    with pytest.raises(KeyError, match="known datasets: toy"):
        fetch_dataset(_manifest(), "nope", tmp_path)


def test_fr_ben_28_cli_rejects_unknown_dataset(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["fetch", "nope", "--data-dir", str(tmp_path)])
    assert result.exit_code != 0
    assert "omop" in result.output
