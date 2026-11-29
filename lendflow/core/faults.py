"""Lab fault injection.

A small in-memory registry of named faults the test lab can switch on to exercise failure paths
(delayed events, broken schemas, slow dependencies). Ported from the Java `lab/FaultRegistry` and
`lab/FaultKeys`. In-process state is fine: the lab is a single-process test affordance.
"""

from __future__ import annotations

from threading import Lock


class FaultKeys:
    EVENT_DELAY = "event-delay"
    SCHEMA_V2_BREAKING = "schema-v2-breaking"
    EMI_ROUNDING = "emi-rounding"
    SLOW_DEPENDENCY = "slow-dependency"
    POISON_MESSAGE = "poison-message"
    # Auth / OTP affordances the Test Lab can switch on.
    FIXED_OTP = "fixed-otp"
    OTP_EXPIRY_IGNORED = "otp-expiry-ignored"
    # eKYC and upload affordances.
    EKYC_TIMEOUT = "ekyc-timeout"
    UPLOAD_SIZE_OFF = "upload-size-off"
    INFECTED_UPLOAD = "infected-upload"
    # Credit engine affordances.
    GRADE_BOUNDARY = "grade-boundary"
    SECURED_RATE_FLOOR = "secured-rate-floor"
    RATE_UNIT_MISMATCH = "rate-unit-mismatch"
    # Contract / disbursement / end-of-day affordances.
    DPD_GROUP_BOUNDARY = "dpd-group-boundary"
    MAKER_CHECKER_SAME = "maker-checker-same"
    DISBURSE_BEFORE_PLEDGE = "disburse-before-pledge"


class FaultRegistry:
    def __init__(self) -> None:
        self._enabled: set[str] = set()
        self._lock = Lock()

    def enabled(self, key: str) -> bool:
        with self._lock:
            return key in self._enabled

    def set(self, key: str, on: bool) -> None:
        with self._lock:
            if on:
                self._enabled.add(key)
            else:
                self._enabled.discard(key)

    def clear(self) -> None:
        with self._lock:
            self._enabled.clear()

    def active(self) -> list[str]:
        with self._lock:
            return sorted(self._enabled)


# One registry for the process.
faults = FaultRegistry()
