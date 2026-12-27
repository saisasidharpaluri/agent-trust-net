"""Local agent runtime keeping Ed25519 private keys isolated from the hub."""

from __future__ import annotations

from typing import Any

from agenttrust.crypto import derive_agent_id, generate_keypair, sign_envelope
from agenttrust.models import AgentRegistration, SignedEnvelope


class AgentRuntime:
    """Represents an autonomous agent holding its own private signing key."""

    def __init__(
        self,
        *,
        name: str,
        role: str,
        owner_id: str,
        capabilities: list[str],
        declared_permissions: list[str],
        description: str = "",
        is_adversarial: bool = False,
        initial_score: float | None = None,
        initial_completed_tasks: int = 0,
    ) -> None:
        self._private_key_b64, self.public_key_b64 = generate_keypair()
        self.name = name
        self.role = role
        self.owner_id = owner_id
        self.capabilities = list(capabilities)
        self.declared_permissions = list(declared_permissions)
        self.description = description
        self.is_adversarial = is_adversarial
        self.initial_score = initial_score
        self.initial_completed_tasks = initial_completed_tasks
        self.agent_id = derive_agent_id(name, self.public_key_b64)

    def registration(self) -> AgentRegistration:
        return AgentRegistration(
            name=self.name,
            role=self.role,
            owner_id=self.owner_id,
            public_key_b64=self.public_key_b64,
            capabilities=self.capabilities,
            declared_permissions=self.declared_permissions,
            description=self.description,
            is_adversarial=self.is_adversarial,
            initial_score=self.initial_score,
            initial_completed_tasks=self.initial_completed_tasks,
        )

    def sign(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        claimed_sender_id: str | None = None,
        timestamp_ms: int | None = None,
        nonce: str | None = None,
    ) -> SignedEnvelope:
        """Sign an envelope with this agent's private key.

        `claimed_sender_id` allows attack simulations (e.g. Impersonation) to
        explicitly forge the `sender_id` header while signing with the attacker's key.
        """
        return sign_envelope(
            sender_id=claimed_sender_id or self.agent_id,
            action=action,
            payload=payload,
            private_key_b64=self._private_key_b64,
            timestamp_ms=timestamp_ms,
            nonce=nonce,
        )
