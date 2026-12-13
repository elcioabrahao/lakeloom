"""The pinned artefact manifest (FR-BEN-02): what to download, from where, and its checksum."""

from datetime import date
from pathlib import Path, PurePosixPath
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = ["MANIFEST_PATH", "Artefact", "DatasetEntry", "Manifest", "load_manifest"]

MANIFEST_PATH = Path(__file__).with_name("manifest.yaml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Artefact(_Strict):
    """One downloadable file, pinned by URL and SHA-256."""

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str
    url: str = Field(pattern=r"^https://")
    version: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(gt=0)
    licence: str
    retrieved: date
    # Where the file lands, relative to the cache directory (POSIX, no ``..``).
    path: str

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        pure = PurePosixPath(value)
        if pure.is_absolute() or ".." in pure.parts or "\\" in value:
            raise ValueError(f"path must be relative and stay inside the cache: {value!r}")
        return value


class DatasetEntry(_Strict):
    title: str
    artefacts: list[Artefact] = Field(min_length=1)


class Manifest(_Strict):
    schema_version: Literal[1]
    datasets: dict[str, DatasetEntry]

    @model_validator(mode="after")
    def _unique(self) -> "Manifest":
        ids: set[str] = set()
        paths: set[str] = set()
        for entry in self.datasets.values():
            for artefact in entry.artefacts:
                if artefact.id in ids:
                    raise ValueError(f"duplicate artefact id {artefact.id!r}")
                if artefact.path in paths:
                    raise ValueError(f"duplicate artefact path {artefact.path!r}")
                ids.add(artefact.id)
                paths.add(artefact.path)
        return self

    def dataset(self, name: str) -> DatasetEntry:
        try:
            return self.datasets[name]
        except KeyError:
            known = ", ".join(sorted(self.datasets))
            raise KeyError(f"unknown dataset {name!r}; known datasets: {known}") from None


def load_manifest(path: Path = MANIFEST_PATH) -> Manifest:
    return Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
