"""Credential helpers — runtime SA impersonation only; never download keys."""

from __future__ import annotations

import google.auth
from google.auth import impersonated_credentials
from google.auth.credentials import Credentials


class AdminCredentialFallbackError(RuntimeError):
    """Raised when code would use administrative ADC as a runtime identity."""


def get_runtime_credentials(
    runtime_sa: str | None,
    *,
    scopes: list[str] | None = None,
) -> tuple[Credentials, str]:
    """Return impersonated runtime credentials and the effective principal label.

    Administrative ADC must never be used as a runtime fallback. Callers that need
    cloud access must set CONTEXTGUARD_RUNTIME_SA (or pass runtime_sa explicitly).
    """
    if not runtime_sa or not str(runtime_sa).strip():
        raise AdminCredentialFallbackError(
            "CONTEXTGUARD_RUNTIME_SA is required for cloud operations. "
            "Administrative ADC must not be used as a runtime fallback."
        )
    scopes = scopes or ["https://www.googleapis.com/auth/cloud-platform"]
    source, _ = google.auth.default(scopes=scopes)
    creds = impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=runtime_sa,
        target_scopes=scopes,
        lifetime=3600,
    )
    return creds, runtime_sa
