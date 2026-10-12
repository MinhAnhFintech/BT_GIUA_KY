"""Company documents (stage 5): Zenodo index, manual upload, text/OCR, FTS5 search."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from backend.app.core.config import PROJECT_ROOT

CONFIG_FILE = PROJECT_ROOT / "config" / "documents.yaml"


class DocumentError(Exception):
    """An expected failure with a stable code (mapped to the API error envelope)."""

    def __init__(self, code: str, message: str, status: int = 422, details: Any = None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, Any]:
    document = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict) or not str(document.get("version", "")).strip():
        raise ValueError("documents.yaml: version required")
    if set(document["types"]) - {
        "annual_report",
        "financial_statement_year",
        "financial_statement_quarter",
        "business_results",
        "company_news",
        "other",
    }:
        raise ValueError("documents.yaml: unknown document type")
    if not document["zenodo"]["allowed_licenses"]:
        raise ValueError("documents.yaml: allowed_licenses must not be empty")
    return document


def load_documents_config(path: Path | None = None) -> dict[str, Any]:
    """Versioned document settings (not part of the scoring config_hash: no score uses them)."""
    return _load(str(path or CONFIG_FILE))


def storage_dir(cfg: dict[str, Any]) -> Path:
    folder = PROJECT_ROOT / cfg["storage_dir"]
    folder.mkdir(parents=True, exist_ok=True)
    return folder
