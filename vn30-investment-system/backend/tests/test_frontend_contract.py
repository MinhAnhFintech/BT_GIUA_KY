"""The dashboard explains every flag the backend can emit (flag legend, stage 4)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [*(ROOT / "backend" / "app" / "analysis").glob("*.py"), ROOT / "backend/app/api/main.py"]
EMIT = re.compile(r"""flags?\.(?:add|append)\(\s*f?["']([A-Z][A-Z0-9_]+)""")
NAMED = re.compile(r'"(NO_NEWS|NO_RELEVANT_NEWS|SECTOR_UNMAPPED)"')


def backend_flags() -> set[str]:
    codes: set[str] = set()
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        codes |= set(EMIT.findall(text)) | set(NAMED.findall(text))
    return codes


def test_every_backend_flag_has_a_legend_entry():
    legend = (ROOT / "frontend" / "src" / "lib" / "labels.ts").read_text(encoding="utf-8")
    keys = set(re.findall(r"^  ([A-Z][A-Z0-9_]+): \{", legend, flags=re.M))
    flags = backend_flags()
    assert {"VOLATILE_MARGIN", "MARGIN_PEAK_CAP", "TA_GAP_IN_WINDOW", "NO_NEWS"} <= flags
    assert flags - keys == set(), "flag without a legend in frontend/src/lib/labels.ts"
