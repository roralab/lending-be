"""The banker domain (app B).

In the original system B was a separate service A called synchronously for the simulated eKYC and
for pricing a loan. In this monolith those become in-process calls (``ekyc_sim``, and the pricing
added in a later phase); the queues, decisions and customer-360 views arrive with Phase 5.
"""

from __future__ import annotations


class BankerUnavailable(Exception):
    """The simulated banker is slow or down (stands in for the Java circuit breaker / timeout)."""
