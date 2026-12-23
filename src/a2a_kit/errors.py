"""Turn an exception into text that is safe to send to a remote caller."""
from __future__ import annotations

import re

# Only these fixed phrases ever leave the server; the exception's own text never does.
_KNOWN = [
    (r"\b429\b|resource_exhausted|quota", "quota exceeded (429)"),
    (r"\b503\b|\bunavailable\b|overloaded", "model overloaded or unavailable (503)"),
    (r"\b40[13]\b|unauthenticated|permission_denied|api[ _]key", "authentication with an upstream service failed (401)"),
    (r"timed out|timeout", "timeout while processing the request"),
]


def public_error(exc: BaseException) -> str:
    """A generic description of `exc`. Log the exception itself on the server."""
    detail = f"{type(exc).__name__}: {exc}".lower()
    for pattern, phrase in _KNOWN:
        if re.search(pattern, detail):
            return phrase
    return "internal error"
