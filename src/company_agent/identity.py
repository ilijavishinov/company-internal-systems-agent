"""Who is asking, and the signed tokens that prove it to each system."""

from __future__ import annotations

import time

import jwt

ISSUER = "company-agent-demo"
ALGORITHM = "HS256"
SYSTEM_TOKEN_SECONDS = 300
SESSION_SECONDS = 12 * 3600
SESSION_AUDIENCE = "chat"


class TokenIssuer:
    """Signs tokens. In production the company's identity provider does this."""

    def __init__(self, secret: str) -> None:
        self._secret = secret

    def for_system(self, email: str, system: str) -> str:
        """A token that proves the person to one system and is useless for another."""
        return self._sign(email, system, SYSTEM_TOKEN_SECONDS)

    def for_session(self, email: str) -> str:
        return self._sign(email, SESSION_AUDIENCE, SESSION_SECONDS)

    def read_session(self, token: str) -> str | None:
        """The email in a session token, or None when it is not valid."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                audience=SESSION_AUDIENCE,
                issuer=ISSUER,
                options={"require": ["exp", "sub"]},
            )
        except jwt.InvalidTokenError:
            return None
        return str(claims["sub"])

    def _sign(self, email: str, audience: str, seconds: int) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "sub": email,
            "aud": audience,
            "iat": now,
            "exp": now + seconds,
            "client_id": "company-agent",
        }
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)
