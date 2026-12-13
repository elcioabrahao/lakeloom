"""Run metadata (FR-BEN-25) and the Lakeloom container's memory (spec §7, operational)."""

import json
import os
import platform
import re
import subprocess
from pathlib import Path
from typing import Any

from lakeloom_bench.datasets.manifest import load_manifest

__all__ = ["compose_argv", "container_memory_mib", "run_metadata"]


def compose_argv(repo: Path) -> list[str]:
    compose = repo / "deploy" / "compose"
    return [
        "docker",
        "compose",
        "-f",
        str(compose / "docker-compose.yml"),
        "-f",
        str(compose / "docker-compose.bench.yml"),
    ]


def _run(argv: list[str], cwd: Path | None = None) -> str | None:
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv
            argv, capture_output=True, text=True, timeout=60, check=False, cwd=cwd
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def _memory_total() -> int | None:
    if platform.system() == "Darwin":
        out = _run(["sysctl", "-n", "hw.memsize"])
        return int(out) if out and out.isdigit() else None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def _images(repo: Path) -> dict[str, str]:
    out = _run([*compose_argv(repo), "images", "--format", "json"])
    if not out:
        return {}
    try:
        rows: list[dict[str, Any]] = (
            json.loads(out)
            if out.startswith("[")
            else [json.loads(line) for line in out.splitlines() if line.strip()]
        )
    except json.JSONDecodeError:
        return {}
    images: dict[str, str] = {}
    for row in rows:
        service = str(row.get("ContainerName") or row.get("Service") or "")
        images[service] = f"{row.get('Repository')}:{row.get('Tag')}"
    return dict(sorted(images.items()))


def run_metadata(repo: Path, extra: dict[str, Any]) -> dict[str, Any]:
    commit = _run(["git", "rev-parse", "HEAD"], cwd=repo)
    dirty = _run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=repo)
    manifest = load_manifest()
    return {
        "lakeloom": {"commit": commit, "dirty": bool(dirty)},
        "stack_images": _images(repo),
        "datasets": {
            name: {a.id: {"version": a.version, "sha256": a.sha256} for a in entry.artefacts}
            for name, entry in sorted(manifest.datasets.items())
        },
        "host": {
            "os": f"{platform.system()} {platform.release()}",
            "machine": platform.machine(),
            "cpus": os.cpu_count(),
            "memory_bytes": _memory_total(),
            "python": platform.python_version(),
        },
        **extra,
    }


_UNITS = {
    "B": 1 / 2**20,
    "KiB": 1 / 1024,
    "MiB": 1.0,
    "GiB": 1024.0,
    "kB": 1 / 1024,
    "MB": 1.0,
    "GB": 1024.0,
}


def container_memory_mib(repo: Path, service: str = "lakeloom") -> float | None:
    """Current memory use of a compose service's container, or None if unknown."""
    cid = _run([*compose_argv(repo), "ps", "-q", service])
    if not cid:
        return None
    out = _run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", cid.splitlines()[0]])
    match = re.match(r"([\d.]+)\s*([A-Za-z]+)", out or "")
    if not match or match[2] not in _UNITS:
        return None
    return round(float(match[1]) * _UNITS[match[2]], 1)
