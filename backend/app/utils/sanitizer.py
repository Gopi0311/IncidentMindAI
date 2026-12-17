"""Log sanitization and secret redaction helpers.

Ensures obvious credentials, tokens, and connection strings are redacted
before telemetry is sent to external AI providers or persisted in memory.
"""

import re

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Private keys
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.IGNORECASE,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    # Authorization headers / Bearer tokens
    (
        re.compile(
            r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._\-+/=]+"
        ),
        r"\1[REDACTED_TOKEN]",
    ),
    (
        re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]{12,}"),
        "Bearer [REDACTED_TOKEN]",
    ),
    # Database / service URLs containing embedded passwords
    (
        re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)([^@\s]+)(@)"),
        r"\1[REDACTED_PASSWORD]\3",
    ),
    # Known API key prefixes (Groq, OpenAI, GitHub, AWS) and JWTs
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_ACCESS_KEY]"),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "[REDACTED_JWT]",
    ),
    # Generic key=value / key: value secrets
    (
        re.compile(
            r"(?i)\b(api[_-]?key|secret|password|passwd|pwd|token|access[_-]?token|refresh[_-]?token|webhook[_-]?secret)\b(\s*[:=]\s*['\"]?)([^\s'\",;]+)"
        ),
        r"\1\2[REDACTED]",
    ),
)


def is_secret_configured(value: str | None) -> bool:
    """Return True when a credential env var has a real non-placeholder value."""
    if not value:
        return False
    cleaned = value.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    return not (
        lowered.startswith("your-")
        or lowered.startswith("your_")
        or lowered in {"changeme", "placeholder", "none", "null"}
    )


def redact_secrets(text: str | None) -> str:
    """Redact common API keys, tokens, passwords, and private keys from text."""
    if not text:
        return ""
    sanitized = text
    for pattern, replacement in _REDACTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def sanitize_log_snippet(text: str | None, max_chars: int = 4000) -> str:
    """Redact secrets and bound log snippet length for safe LLM input."""
    cleaned = redact_secrets(text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[:max_chars]}\n...[truncated {len(cleaned) - max_chars} chars]"


def neutralize_prompt_delimiters(text: str | None) -> str:
    """Prevent untrusted log or symptom text from breaking XML prompt boundaries."""
    if not text:
        return ""
    return re.sub(
        r"</?\s*(untrusted_incident_data|recalled_historical_memories)\s*>",
        "[REDACTED_TAG]",
        text,
        flags=re.IGNORECASE,
    )


_SCRIPT_STYLE_RE = re.compile(r"<\s*(script|style|iframe|object|embed)[^>]*>[\s\S]*?<\s*/\s*\1\s*>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def sanitize_user_comment(text: str | None, max_chars: int = 2000) -> str:
    """Strip unsafe HTML/script tags and redact secrets from user-authored comments."""
    if not text:
        return ""
    stripped = _SCRIPT_STYLE_RE.sub("", text)
    stripped = _HTML_TAG_RE.sub("", stripped)
    cleaned = redact_secrets(stripped).strip()
    if len(cleaned) > max_chars:
        return cleaned[:max_chars].strip()
    return cleaned
