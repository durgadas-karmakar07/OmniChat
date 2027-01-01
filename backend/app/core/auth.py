"""Finds out who sent a request.

People sign in with Firebase, on the website. The browser then sends a token with every request.
Only Google can sign such a token, so nobody can make up a token for someone else's account.
"""

from typing import Annotated, Any

import firebase_admin
from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth, credentials
from google.auth.credentials import AnonymousCredentials
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.db.models import User
from app.db.session import SessionDep


class NoCredentials(credentials.Base):
    """Checking a token only takes Google's public keys, so this API needs no secret for it."""

    def get_credential(self) -> AnonymousCredentials:
        return AnonymousCredentials()


firebase_admin.initialize_app(NoCredentials(), {"projectId": settings.firebase_project_id})

bearer = HTTPBearer(auto_error=False, description="The ID token of a signed-in Firebase user")


def check_token(token: str) -> dict[str, Any]:
    """Read who sent a request, or refuse it. Now and then this downloads Google's public keys."""
    try:
        # The clocks of Google and of this server can differ a little.
        return auth.verify_id_token(token, clock_skew_seconds=10)
    except (ValueError, auth.InvalidIdTokenError):
        raise HTTPException(
            status_code=401,
            detail={"code": "signed_out", "message": "Sign in to use OmniChat."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


async def get_current_user(
    header: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: SessionDep,
) -> User:
    """Find the user who sent this request. The first time, they are added to the database."""
    # In a thread, so that a download does not hold up everybody else.
    claims = await run_in_threadpool(check_token, header.credentials if header else "")

    find_user = select(User).where(User.firebase_uid == claims["uid"])
    user = await session.scalar(find_user)
    if user is None:
        # The website can send two requests at once. The second one then changes nothing here.
        await session.execute(
            insert(User)
            .values(firebase_uid=claims["uid"], email=claims.get("email"))
            .on_conflict_do_nothing()
        )
        await session.commit()
        user = (await session.scalars(find_user)).one()
    # This gives the connection back. The request may have to wait for a slow company now, and
    # there are only a few connections for all users together.
    await session.commit()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
