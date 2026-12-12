"""Administrative ADC must never be a runtime identity."""

from __future__ import annotations

import pytest

from contextguard.auth import AdminCredentialFallbackError, get_runtime_credentials


def test_missing_runtime_sa_raises() -> None:
    with pytest.raises(AdminCredentialFallbackError, match="must not be used"):
        get_runtime_credentials(None)


def test_blank_runtime_sa_raises() -> None:
    with pytest.raises(AdminCredentialFallbackError):
        get_runtime_credentials("  ")


def test_live_context_token_requires_runtime_sa(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextguard.context_client import ContextClient

    monkeypatch.delenv("CONTEXTGUARD_RUNTIME_SA", raising=False)
    client = ContextClient(project_id="p", location="us", mode="live", runtime_sa=None)
    assert client.runtime_sa is None
    with pytest.raises(RuntimeError, match="must not be used"):
        client._access_token()
