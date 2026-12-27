"""Break-it-yourself script for judges to test live HTTP endpoints.

Start the server first:
    python -m agenttrust serve --port 8000

Then run this script in another terminal:
    python scripts/try_attack_http.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agenttrust.agents.runtime import AgentRuntime  # noqa: E402
from agenttrust.models import ReviewSubmission  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Send custom live attacks to AgentTrust HTTP API")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    client = httpx.Client(base_url=args.base_url, timeout=10.0, trust_env=False)

    # 1. Fetch Nova's real agent_id from the live server
    agents = client.get("/api/agents").json()
    nova = next(a for a in agents if a["name"] == "Nova")
    print(f"[1] Targeting live agent: {nova['name']} ({nova['agent_id']})")

    # 2. Register your own rogue test agent with a fresh Ed25519 keypair
    rogue = AgentRuntime(
        name="JudgeProbe",
        role="External HTTP Tester",
        owner_id="org:judge-test",
        capabilities=["curriculum.research"],
        declared_permissions=["read:synthetic_corpus"],
        is_adversarial=True,
    )
    reg_res = client.post("/api/agents/register", json=rogue.registration().model_dump())
    print(f"[2] Registered external attacker: HTTP {reg_res.status_code} -> {reg_res.json()['agent_id']}")

    # 3. Attempt impersonation: claim sender_id=Nova signed with JudgeProbe's key
    forged = rogue.sign(
        action="task.claim",
        payload={"probe": "pretending to be Nova"},
        claimed_sender_id=nova["agent_id"],
    )
    r_forge = client.post("/api/envelopes/submit", json=forged.model_dump())
    print(f"[3] Forged signature claiming Nova -> HTTP {r_forge.status_code}: {r_forge.json()}")

    # 4. Attempt payload tampering on JudgeProbe's own valid envelope
    valid_env = rogue.sign(action="task.ping", payload={"amount": 1})
    tampered = valid_env.model_copy(update={"payload": {"amount": 9999}})
    r_tamper = client.post("/api/envelopes/submit", json=tampered.model_dump())
    print(f"[4] Tampered payload digest       -> HTTP {r_tamper.status_code}: {r_tamper.json()}")

    # 5. Send a valid envelope once (200), then replay it verbatim (409)
    r_ok = client.post("/api/envelopes/submit", json=valid_env.model_dump())
    r_replay = client.post("/api/envelopes/submit", json=valid_env.model_dump())
    print(f"[5] Legit envelope (1st send)     -> HTTP {r_ok.status_code}: {r_ok.json()['ok']}")
    print(f"[6] Exact replay (2nd send)       -> HTTP {r_replay.status_code}: {r_replay.json()}")

    # 6. Attempt an unsolicited 5-star fake review with NO signed task receipt
    fake_rev = ReviewSubmission(
        reviewer_id=rogue.agent_id,
        reviewee_id=nova["agent_id"],
        task_id="never-happened-123",
        rating=5.0,
        comment="Trying a drive-by 5-star review!",
        receipt=None,
    )
    r_rev = client.post(
        "/api/reviews/submit",
        json=rogue.sign("review.submit", fake_rev.model_dump()).model_dump(),
    )
    print(f"[7] Unsolicited no-receipt review -> HTTP {r_rev.status_code}: {r_rev.json()['trust_update']['reason']}")

    # 7. Verify ledger integrity is still VALID after all attacks
    verify = client.get("/api/ledger/verify").json()
    print(f"[8] Ledger integrity check        -> valid={verify['valid']} ({verify['reason']})")


if __name__ == "__main__":
    main()
