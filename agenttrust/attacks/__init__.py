"""Runnable attack simulations for AgentTrust."""

from agenttrust.attacks.bad_work import run_bad_work_attack
from agenttrust.attacks.fake_reviews import run_fake_reviews_attack
from agenttrust.attacks.impersonation import run_impersonation_attack

__all__ = [
    "run_impersonation_attack",
    "run_fake_reviews_attack",
    "run_bad_work_attack",
]
