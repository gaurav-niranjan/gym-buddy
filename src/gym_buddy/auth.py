"""Who is making a request: a Clerk session token, verified on every request.

The frontend signs the user in with Clerk, then sends each API request with
    Authorization: Bearer <session token>
The token is a JWT signed by Clerk. Clerk's SDK checks, without calling Clerk
for each request (it caches Clerk's public keys):
- the signature, so the token was made by your Clerk instance and not changed
- exp and nbf, so it is in date (session tokens last about a minute and the
  frontend refreshes them)
- azp, so it was issued to one of FRONTEND_ORIGINS and not to some other site
The user id is the token's `sub` claim. Nothing else in a request is trusted.
"""

import logging
import os
import re

from clerk_backend_api.security import authenticate_request
from clerk_backend_api.security.types import AuthenticateRequestOptions
from dotenv import load_dotenv
from fastapi import HTTPException, Request, status

load_dotenv()

logger = logging.getLogger(__name__)

CLERK_SECRET_KEY = os.environ.get("CLERK_SECRET_KEY")
if not CLERK_SECRET_KEY:
    raise RuntimeError("Set CLERK_SECRET_KEY in .env: the API cannot check who is signed in without it.")

# Sites allowed to call the API: the Next.js app, locally and once deployed.
# Used for both the token's azp check and CORS.
FRONTEND_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.environ.get("GYM_BUDDY_FRONTEND_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]

OPTIONS = AuthenticateRequestOptions(
    secret_key=CLERK_SECRET_KEY,
    authorized_parties=FRONTEND_ORIGINS,
    # Only tokens from a signed-in browser session; not API keys or OAuth tokens.
    accepts_token=["session_token"],
)

# Clerk ids look like user_2RfWKJREkjKbHZy0Wqa5qrHeAnb. The id is also used as a
# folder name, so refuse anything else even from a valid token.
USER_ID_PATTERN = re.compile(r"user_[A-Za-z0-9]{1,64}")


def current_user(request: Request) -> str:
    """The signed-in user's Clerk id, or a 401 response."""
    if not request.headers.get("authorization", "").startswith("Bearer "):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"}
        )

    state = authenticate_request(request, OPTIONS)
    if not state.is_signed_in:
        logger.info("Rejected token: %s", state.reason.value[0] if state.reason else "unknown")
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Your session has expired or is invalid. Sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = (state.payload or {}).get("sub")
    if not isinstance(user_id, str) or not USER_ID_PATTERN.fullmatch(user_id):
        logger.warning("Rejected token with unexpected sub: %r", user_id)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    return user_id
