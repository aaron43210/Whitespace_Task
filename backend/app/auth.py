# Identity: signed dev tokens from the role switcher (PRD FR-13).
# R1 swaps DevTokenVerifier for an OIDC verifier; nothing else changes.
import datetime

import jwt

from app import config

TOKEN_HOURS = 8


class AuthError(Exception):
    """Missing, invalid or expired token."""


def issue_token(role, subject):
    """Purpose: sign a dev token carrying tenant, role and subject (HS256)."""
    if role not in config.ROLES:
        raise ValueError("unknown role")
    if subject.strip() == "":
        raise ValueError("empty subject")
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=TOKEN_HOURS)
    claims = {"tenant": config.TENANT_ID, "role": role, "sub": subject, "exp": expires}
    return jwt.encode(claims, config.TOKEN_SECRET, algorithm="HS256")


def verify_token(authorization_header):
    """Purpose: check the Bearer token and return the identity dict {tenant, role, subject}.
    Raises: AuthError on any problem. The role is only ever taken from a verified token."""
    if authorization_header is None or not authorization_header.startswith("Bearer "):
        raise AuthError("missing bearer token")
    token = authorization_header[len("Bearer "):]
    try:
        claims = jwt.decode(token, config.TOKEN_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as error:
        raise AuthError("invalid token: " + str(error))
    if claims.get("tenant") != config.TENANT_ID:
        raise AuthError("invalid tenant")
    if claims.get("role") not in config.ROLES:
        raise AuthError("invalid role")
    return {"tenant": claims["tenant"], "role": claims["role"], "subject": claims["sub"]}
