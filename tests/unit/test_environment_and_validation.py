from __future__ import annotations

from core.utils.environment import collect_environment_report, report_to_markdown
from core.utils.validation import (
    REDACTED,
    Redactor,
    ValidationError,
    redact_text,
    redact_url,
    validate_source,
)


def test_environment_report_has_required_sections():
    report = collect_environment_report()
    assert report.python_ok is True
    assert report.application_version
    markdown = report_to_markdown(report)
    assert "# Environment Report" in markdown
    assert "FFmpeg" in markdown
    assert "Platform limitations" in markdown


def test_redact_url_removes_credentials_and_sensitive_params():
    url = "https://user:secret@example.com/live/stream.ts?token=abc123&quality=high&sig=xyz"
    out = redact_url(url)
    assert "user" not in out
    assert "secret" not in out
    assert "abc123" not in out
    assert "xyz" not in out
    assert "quality=high" in out
    assert REDACTED in out


def test_redact_text_handles_embedded_urls_and_auth_headers():
    text = "failed GET rtsp://admin:pw@10.0.0.2/stream Authorization: Bearer abcdef123"
    out = redact_text(text)
    assert "admin:pw" not in out
    assert "abcdef123" not in out


def test_redactor_mapping_redacts_sensitive_keys():
    redactor = Redactor(extra_secrets=("mytoken",))
    out = redactor.mapping({"token": "abc", "note": "value mytoken here", "nested": {"password": "p"}})
    assert out["token"] == REDACTED
    assert out["nested"]["password"] == REDACTED
    assert "mytoken" not in out["note"]


def test_validate_source_rejects_private_by_default_and_allows_opt_in():
    for source in ("http://127.0.0.1/live.ts", "http://localhost:8080/x", "file:///tmp/a.ts", "/tmp/a.ts"):
        try:
            validate_source(source)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"expected rejection: {source}")
    assert validate_source("http://127.0.0.1/live.ts", allow_local=True)
    assert validate_source("/tmp/a.ts", allow_local=True)


def test_validate_source_rejects_unknown_schemes_and_empty():
    for bad in ("", "   ", "ftp://example.com/a", "javascript:alert(1)"):
        try:
            validate_source(bad, allow_local=True)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"expected rejection: {bad!r}")
    assert validate_source("https://example.com/a.ts")
