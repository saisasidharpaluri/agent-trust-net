"""Ed25519 identity keys, canonical JSON digests, and signed envelopes."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import uuid
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from agenttrust.models import SignedEnvelope


def now_ms() -> int:
    return int(time.time() * 1000)


def canonical_json(data: Any) -> bytes:
    """Serialize data deterministically for hashing and signing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def generate_keypair() -> tuple[str, str]:
    """Generate a base64-encoded Ed25519 (private_key_b64, public_key_b64) pair."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    priv_raw = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return (
        base64.b64encode(priv_raw).decode("ascii"),
        base64.b64encode(pub_raw).decode("ascii"),
    )


def derive_agent_id(name: str, public_key_b64: str) -> str:
    """Derive a readable DID-style agent ID bound to the public key fingerprint."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "agent"
    fp = sha256_hex(base64.b64decode(public_key_b64))[:8]
    return f"did:agent:{slug}-{fp}"


def sign_bytes(message: bytes, private_key_b64: str) -> str:
    priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_b64))
    sig = priv.sign(message)
    return base64.b64encode(sig).decode("ascii")


def verify_bytes(message: bytes, signature_b64: str, public_key_b64: str) -> bool:
    try:
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        sig = base64.b64decode(signature_b64)
        pub.verify(sig, message)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def envelope_signing_bytes(
    sender_id: str,
    action: str,
    payload_sha256: str,
    timestamp_ms: int,
    nonce: str,
) -> bytes:
    """Build the canonical byte payload signed by an agent."""
    return canonical_json(
        {
            "action": action,
            "nonce": nonce,
            "payload_sha256": payload_sha256,
            "sender_id": sender_id,
            "timestamp_ms": timestamp_ms,
        }
    )


def sign_envelope(
    sender_id: str,
    action: str,
    payload: dict[str, Any],
    private_key_b64: str,
    *,
    timestamp_ms: int | None = None,
    nonce: str | None = None,
) -> SignedEnvelope:
    ts = now_ms() if timestamp_ms is None else timestamp_ms
    n = str(uuid.uuid4()) if nonce is None else nonce
    digest = sha256_hex(canonical_json(payload))
    msg = envelope_signing_bytes(sender_id, action, digest, ts, n)
    sig = sign_bytes(msg, private_key_b64)
    return SignedEnvelope(
        sender_id=sender_id,
        action=action,
        payload=payload,
        payload_sha256=digest,
        timestamp_ms=ts,
        nonce=n,
        signature_b64=sig,
    )


def verify_envelope_crypto(envelope: SignedEnvelope, expected_public_key_b64: str) -> tuple[bool, str, str | None]:
    """Verify payload SHA-256 digest and Ed25519 signature."""
    computed_digest = sha256_hex(canonical_json(envelope.payload))
    if computed_digest != envelope.payload_sha256:
        return False, "Payload SHA-256 digest mismatch (possible tampering).", "PAYLOAD_TAMPERED"

    msg = envelope_signing_bytes(
        envelope.sender_id,
        envelope.action,
        envelope.payload_sha256,
        envelope.timestamp_ms,
        envelope.nonce,
    )
    if not verify_bytes(msg, envelope.signature_b64, expected_public_key_b64):
        return False, "Ed25519 signature verification failed against registered public key.", "SIGNATURE_INVALID"

    return True, "Cryptographic integrity and signature verified.", None
