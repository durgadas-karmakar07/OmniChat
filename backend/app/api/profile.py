"""The name and the photo that the user has chosen."""

from fastapi import APIRouter
from sqlalchemy import select, update

from app.core.auth import CurrentUser
from app.core.jpeg import to_data_url
from app.db.models import User
from app.db.session import SessionDep
from app.schemas.profile import Profile, ProfileChange

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("")
async def read_profile(user: CurrentUser, session: SessionDep) -> Profile:
    """Read what the user has chosen so far."""
    saved = (await session.execute(select(User.name, User.photo).where(User.id == user.id))).one()
    return Profile(name=saved.name, photo=to_data_url(saved.photo) if saved.photo else None)


@router.patch("")
async def change_profile(change: ProfileChange, user: CurrentUser, session: SessionDep) -> Profile:
    """Change the name, the photo or both. None means back to the one of the account."""
    if changes := change.model_dump(exclude_unset=True):
        await session.execute(update(User).where(User.id == user.id).values(**changes))
        await session.commit()
    return await read_profile(user, session)
