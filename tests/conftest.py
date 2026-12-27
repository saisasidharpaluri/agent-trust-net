"""Shared pytest fixtures for AgentTrust."""

from __future__ import annotations

import pytest

from agenttrust.hub import AgentTrustHub


@pytest.fixture()
def hub() -> AgentTrustHub:
    instance = AgentTrustHub(db_path=":memory:")
    yield instance
    instance.close()
