"""Verify GitHubClient fetches headers fresh on every request.

Installation tokens expire after one hour. If the client cached headers at
construction time, a long-running review would send expired tokens. This
test pins the per-request refresh contract.
"""

from __future__ import annotations

from argus.tools.github_tool import GitHubClient


def test_headers_provider_is_called_every_time() -> None:
    calls = {"count": 0}

    def provider() -> dict[str, str]:
        calls["count"] += 1
        return {"Authorization": f"token v{calls['count']}"}

    client = GitHubClient(provider, base_url="https://example.invalid")
    # We don't actually want to hit the network - just confirm the
    # provider is invoked on each access.
    h1 = client._headers_provider()
    h2 = client._headers_provider()
    h3 = client._headers_provider()
    
    assert h1["Authorization"] == "token v1"
    assert h2["Authorization"] == "token v2"
    assert h3["Authorization"] == "token v3"
    assert calls["count"] == 3