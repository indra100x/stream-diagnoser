from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ALLOWED_SCHEMES = {"http", "https", "rtsp", "rtsps", "rtmp", "rtmps", "srt", "file"}

SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "auth",
    "authorization",
    "api_key",
    "apikey",
    "key",
    "secret",
    "password",
    "passwd",
    "pwd",
    "sig",
    "signature",
    "credential",
    "credentials",
    "session",
    "sessionid",
    "user",
    "username",
    "login",
    "expires",
    "policy",
    "hdnts",
    "hdnea",
    "wmsauthsign",
}

REDACTED = "REDACTED"

_BEARER_RE = re.compile(r"(?i)(authorization\s*[:=]\s*)(\S+)(\s+\S+)?")
_USERINFO_RE = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.\-]*://)(?P<user>[^/@\s:]+)(?::(?P<pw>[^/@\s]*))?@")


class ValidationError(ValueError):
    """Raised when user-provided input fails validation."""


def _key_is_sensitive(key: str) -> bool:
    lowered = key.lower()
    if lowered in SENSITIVE_QUERY_KEYS:
        return True
    return any(
        lowered.startswith(prefix) or lowered.endswith(suffix)
        for prefix in ("auth", "token", "secret", "passw", "cred")
        for suffix in ("token", "secret", "password", "key", "sig", "signature", "session")
    )


def redact_url(value: str) -> str:
    """Return a URL-like string with credentials and sensitive parameters redacted."""
    if not value:
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return REDACTED
    scheme = parts.scheme
    if not scheme:
        return redact_text(value)
    host = parts.hostname or ""
    try:
        port = parts.port
    except ValueError:
        port = None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host
    if port is not None:
        netloc = f"{host}:{port}"
    if parts.username or parts.password:
        netloc = f"{REDACTED}@{netloc}" if netloc else REDACTED
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    safe_pairs = [
        (k, REDACTED if _key_is_sensitive(k) else v) for k, v in query_pairs
    ]
    safe_query = urlencode(safe_pairs, doseq=True)
    result = urlunsplit((scheme, netloc, parts.path, safe_query, parts.fragment))
    return result


def redact_text(text: str) -> str:
    """Best-effort redaction for URLs and Authorization headers inside free text."""
    out = _USERINFO_RE.sub(lambda m: f"{m.group('scheme')}{REDACTED}@", text)

    def _redact_url_match(match: re.Match[str]) -> str:
        return redact_url(match.group(0))

    url_re = re.compile(r"[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s\"'<>]+")
    out = url_re.sub(_redact_url_match, out)
    out = _BEARER_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", out)
    return out


class Redactor:
    """Structured logging/report redactor for strings and nested mappings."""

    def __init__(self, extra_secrets: Iterable[str] = ()):
        self._extra = [s for s in extra_secrets if s]

    def text(self, value: str) -> str:
        out = redact_text(value)
        for secret in self._extra:
            out = out.replace(secret, REDACTED)
        return out

    def _value(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return self.mapping(value)
        if isinstance(value, (list, tuple)):
            return [self._value(item) for item in value]
        return value

    def mapping(self, data: dict) -> dict:
        result: dict = {}
        for k, v in data.items():
            if isinstance(k, str) and _key_is_sensitive(k):
                result[k] = REDACTED
            else:
                result[k] = self._value(v)
        return result


def is_private_host(host: str) -> bool:
    if not host:
        return True
    lowered = host.lower().rstrip(".")
    if lowered in {"localhost", "localhost.localdomain"} or lowered.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(lowered.strip("[]"))
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


def validate_source(source: str, *, allow_local: bool = False, allowed_schemes: set[str] | None = None) -> str:
    """Validate a local path or URL. Returns a normalized source string.

    Private/loopback network targets are rejected unless ``allow_local`` is set.
    """
    if not isinstance(source, str) or not source.strip():
        raise ValidationError("Source must be a non-empty string")
    source = source.strip()
    allowed = allowed_schemes or ALLOWED_SCHEMES
    try:
        parts = urlsplit(source)
    except ValueError as exc:
        raise ValidationError(f"Invalid source URL: {exc}") from exc
    if parts.scheme:
        scheme = parts.scheme.lower()
        if scheme not in allowed:
            raise ValidationError(f"Unsupported URL scheme: {scheme}")
        if scheme == "file":
            if not allow_local:
                raise ValidationError("file:// sources require explicit local-source opt-in")
            return source
        if not parts.hostname:
            raise ValidationError("URL is missing a host")
        if not allow_local and is_private_host(parts.hostname):
            raise ValidationError(
                "Local/private network sources are disabled by default; enable local sources explicitly"
            )
        return source
    # Windows drive paths like C:\... or plain local file paths
    if not allow_local:
        raise ValidationError("Local file sources require explicit local-source opt-in")
    return source


def require_finite(value: float, name: str) -> float:
    import math

    if not math.isfinite(value):
        raise ValidationError(f"{name} must be finite")
    return value
