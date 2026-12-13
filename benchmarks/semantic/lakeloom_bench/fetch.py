"""Download and verify a dataset's pinned artefacts (FR-BEN-01, FR-BEN-02, NFR-BEN-01).

Each artefact lands at ``<cache>/<path>``. A file already there with the pinned SHA-256 is
kept; a download goes to ``<path>.part`` first and only replaces the target after its
checksum matched, so the cache never holds a half-written or unverified file. A file in
the cache whose checksum differs is never overwritten silently: the fetch stops and says
how to recover. After a successful fetch ``<cache>/<dataset>/provenance.json`` records
URL, version, checksum and licence of every artefact, for run metadata (FR-BEN-25).
"""

import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

from lakeloom_bench.datasets.manifest import Artefact, Manifest

__all__ = ["ChecksumMismatchError", "FetchError", "FetchResult", "fetch_dataset", "sha256_of"]

_CHUNK = 1 << 20


class FetchError(Exception):
    """A download failed or produced a file that does not match the manifest."""


class ChecksumMismatchError(FetchError):
    def __init__(self, artefact: Artefact, path: Path, actual: str, *, cached: bool) -> None:
        self.artefact = artefact
        self.actual = actual
        where = "cached file" if cached else "downloaded file"
        hint = (
            f"Delete {path} to download it again, or update the manifest pin if the "
            "upstream file legitimately changed (and record why in the ADR)."
            if cached
            else "The upstream file differs from the pinned one; inspect it before updating "
            "the manifest pin (and record why in the ADR)."
        )
        super().__init__(
            f"checksum mismatch for {artefact.id} ({where} {path}):\n"
            f"  expected sha256 {artefact.sha256}\n"
            f"  actual   sha256 {actual}\n"
            f"  url {artefact.url}\n{hint}"
        )


@dataclass(frozen=True)
class FetchResult:
    artefact: Artefact
    path: Path
    status: Literal["cached", "downloaded"]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _download(client: httpx.Client, artefact: Artefact, target: Path) -> None:
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        with client.stream("GET", artefact.url) as response:
            if response.status_code != 200:
                raise FetchError(
                    f"download of {artefact.id} failed: HTTP {response.status_code} "
                    f"from {artefact.url}"
                )
            with part.open("wb") as handle:
                for chunk in response.iter_bytes(_CHUNK):
                    digest.update(chunk)
                    handle.write(chunk)
    except httpx.HTTPError as exc:
        part.unlink(missing_ok=True)
        raise FetchError(f"download of {artefact.id} failed: {exc!r} ({artefact.url})") from exc
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    actual = digest.hexdigest()
    if actual != artefact.sha256:
        part.unlink(missing_ok=True)
        raise ChecksumMismatchError(artefact, target, actual, cached=False)
    os.replace(part, target)


def _write_provenance(cache: Path, dataset: str, artefacts: list[Artefact]) -> None:
    records = [
        {
            "id": a.id,
            "url": a.url,
            "version": a.version,
            "sha256": a.sha256,
            "size": a.size,
            "licence": a.licence,
            "retrieved": a.retrieved.isoformat(),
            "path": a.path,
        }
        for a in sorted(artefacts, key=lambda a: a.id)
    ]
    target = cache / dataset / "provenance.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"dataset": dataset, "artefacts": records}, indent=2, sort_keys=True)
    target.write_text(text + "\n", encoding="utf-8")


def fetch_dataset(
    manifest: Manifest,
    dataset: str,
    cache: Path,
    *,
    client: httpx.Client | None = None,
    on_result: Callable[[FetchResult], None] | None = None,
) -> list[FetchResult]:
    """Make every artefact of ``dataset`` present and verified in ``cache``."""
    entry = manifest.dataset(dataset)
    own_client = client is None
    http = client or httpx.Client(
        follow_redirects=True,
        timeout=httpx.Timeout(60, connect=15),
        headers={"User-Agent": "lakeloom-bench"},
    )
    results: list[FetchResult] = []
    try:
        for artefact in entry.artefacts:
            target = cache / artefact.path
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                actual = sha256_of(target)
                if actual != artefact.sha256:
                    raise ChecksumMismatchError(artefact, target, actual, cached=True)
                result = FetchResult(artefact, target, "cached")
            else:
                _download(http, artefact, target)
                result = FetchResult(artefact, target, "downloaded")
            results.append(result)
            if on_result is not None:
                on_result(result)
    finally:
        if own_client:
            http.close()
    _write_provenance(cache, dataset, entry.artefacts)
    return results
