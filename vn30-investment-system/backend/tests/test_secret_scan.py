"""The pre-commit fallback scanner must catch the key format that leaked once."""

from scripts.secret_scan import FORBIDDEN_FILES, scan_text

# Built at runtime so this file itself never contains a key-shaped literal.
SYNTHETIC_KEY = "vnstock" + "_" + "0123456789abcdef" * 2


def test_vnstock_key_is_detected_without_echoing_value():
    findings = scan_text(f"VNSTOCK_API_KEY= {SYNTHETIC_KEY}", ".env.example")
    assert findings == [".env.example: vnstock-api-key"]
    assert SYNTHETIC_KEY not in " ".join(findings)


def test_placeholder_example_passes():
    assert scan_text("VNSTOCK_API_KEY=\nVNSTOCK_AGENT_TARGETS=none", ".env.example") == []


def test_env_files_are_forbidden_but_example_is_allowed():
    assert FORBIDDEN_FILES.search("vn30-investment-system/.env")
    assert FORBIDDEN_FILES.search(".env.local")
    assert not FORBIDDEN_FILES.search("vn30-investment-system/.env.example")
