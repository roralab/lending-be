"""Staff sign-in for the banker workbench and the operations desk.

Staff get a natively signed JWT, the same way customers do. The accounts are the fixed test
directory of ``docs/test-accounts.md`` — a
development affordance, so the shared password is read from ``STAFF_PASSWORD`` (default matches the
documented one) and nothing real is involved.
"""

from __future__ import annotations

from lendflow.core.config import get_settings
from lendflow.core.errors import ApiException
from lendflow.core.ratelimit import record_failed_sign_in, require_sign_in_budget
from lendflow.core.security import Roles, create_access_token
from lendflow.domains.customer.schemas import TokenRequest, TokenResponse

# Username -> roles (design section 2; the eight staff accounts).
_DIRECTORY: dict[str, list[str]] = {
    "kyc.officer1": [Roles.KYC_OFFICER],
    "credit.officer1": [Roles.CREDIT_OFFICER],
    "credit.manager1": [Roles.CREDIT_MANAGER],
    "appraiser1": [Roles.APPRAISER],
    "ops.maker1": [Roles.OPS_MAKER],
    "ops.maker2": [Roles.OPS_MAKER],
    "ops.checker1": [Roles.OPS_CHECKER],
    "admin": [
        Roles.KYC_OFFICER,
        Roles.CREDIT_OFFICER,
        Roles.CREDIT_MANAGER,
        Roles.APPRAISER,
        Roles.OPS_MAKER,
        Roles.OPS_CHECKER,
        Roles.ADMIN,
    ],
}


def token(request: TokenRequest) -> TokenResponse:
    settings = get_settings()
    username = (request.phone or "").strip()  # the form reuses the phone field for the username
    require_sign_in_budget(username)
    roles = _DIRECTORY.get(username)
    if roles is None or (request.password or "") != settings.resolved_staff_password():
        record_failed_sign_in(username)
        raise ApiException.code_(401, "INVALID_CREDENTIALS")
    access = create_access_token(
        username, roles, extra={"preferred_username": username}, settings=settings
    )
    return TokenResponse(access_token=access, expires_in=settings.access_token_ttl_minutes * 60)
